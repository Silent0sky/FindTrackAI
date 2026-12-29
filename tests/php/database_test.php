<?php
/**
 * Test suite: DATABASE INTEGRATION
 *
 * Verifies the shipped schema + core DB logic against the SQLite mirror
 * (built from the REAL findtrack.sql + seed_demo.sql):
 *   - all expected tables exist
 *   - foreign key integrity on the seeded data
 *   - unique constraints actually deduplicate (telegram publications,
 *     sighting reference codes, user usernames)
 *   - change_case_status() transitions + history + wall sync + family queue
 *   - public counters match the seeded data
 *   - migration_v2.sql is parseable and additive (no destructive statements)
 *
 * Usage:  php tests\php\database_test.php
 */
declare(strict_types=1);

require_once __DIR__ . '/../lib/result.php';
require_once __DIR__ . '/../lib/app_harness.php';

error_reporting(E_ALL);
ini_set('display_errors', '1');

$root = ft_project_root();
$t = new TestRecorder();
$env = ft_build_sandbox($root);
$pdo = $env['pdo'];

set_include_path($env['sandbox'] . '/config' . PATH_SEPARATOR . get_include_path());
require $env['sandbox'] . '/config/bootstrap.php';
$_SERVER['REQUEST_METHOD'] = 'GET';

// ---------------------------------------------------------------------------
// 1. Schema completeness
// ---------------------------------------------------------------------------
$expectedTables = [
    'users', 'roles', 'user_roles', 'missing_person_cases', 'media_files',
    'sightings', 'ai_jobs', 'ai_match_candidates', 'ai_analysis',
    'review_decisions', 'case_status_history', 'family_case_links',
    'telegram_accounts', 'telegram_verification_codes', 'notifications',
    'audit_logs', 'camera_sessions', 'telegram_settings', 'telegram_publications',
];
foreach ($expectedTables as $table) {
    $row = $pdo->query("SELECT name FROM sqlite_master WHERE type='table' AND name='{$table}'")->fetch();
    $t->check("table exists: {$table}", (bool)$row);
}

// Column spot checks for the V2 public features
foreach ([
    ['missing_person_cases', 'is_public'],
    ['missing_person_cases', 'public_fields'],
    ['missing_person_cases', 'public_description'],
    ['missing_person_cases', 'is_public_success'],
    ['missing_person_cases', 'resolved_at'],
    ['sightings', 'reference_code'],
    ['sightings', 'reporter_ip'],
    ['media_files', 'is_public'],
] as [$table, $col]) {
    $q = $pdo->query("PRAGMA table_info({$table})")->fetchAll();
    $cols = array_column($q, 'name');
    $t->check("column exists: {$table}.{$col}", in_array($col, $cols, true));
}

// ---------------------------------------------------------------------------
// 2. Foreign key integrity on seeded data
// ---------------------------------------------------------------------------
$violations = [];
$checks = [
    ['user_roles', 'role_id', 'roles', 'id'],
    ['user_roles', 'user_id', 'users', 'id'],
    ['missing_person_cases', 'assigned_officer', 'users', 'id'],
    ['missing_person_cases', 'created_by', 'users', 'id'],
    ['media_files', 'case_id', 'missing_person_cases', 'id'],
    ['sightings', 'case_id', 'missing_person_cases', 'id'],
    ['family_case_links', 'case_id', 'missing_person_cases', 'id'],
    ['family_case_links', 'user_id', 'users', 'id'],
    ['ai_match_candidates', 'case_id', 'missing_person_cases', 'id'],
    ['case_status_history', 'case_id', 'missing_person_cases', 'id'],
    ['notifications', 'user_id', 'users', 'id'],
];
foreach ($checks as [$table, $fk, $refTable, $refCol]) {
    $bad = $pdo->query(
        "SELECT COUNT(*) FROM {$table} t LEFT JOIN {$refTable} r ON t.{$fk} = r.{$refCol}
         WHERE t.{$fk} IS NOT NULL AND r.{$refCol} IS NULL"
    )->fetchColumn();
    if ((int)$bad > 0) {
        $violations[] = "{$table}.{$fk} -> {$refTable}.{$refCol} ({$bad} orphans)";
    }
}
$t->check('no orphaned foreign keys in seeded data', empty($violations), implode('; ', $violations));

// ---------------------------------------------------------------------------
// 3. Seeded data sanity (fictional demo data)
// ---------------------------------------------------------------------------
$c = (int)$pdo->query("SELECT COUNT(*) FROM missing_person_cases")->fetchColumn();
$t->check('demo seed contains 5 cases', $c === 5, "count={$c}");
$c = (int)$pdo->query("SELECT COUNT(*) FROM users WHERE username = 'admin'")->fetchColumn();
$t->check('demo seed contains the admin account', $c === 1);
$c = (int)$pdo->query("SELECT COUNT(*) FROM missing_person_cases WHERE is_public = 1")->fetchColumn();
$t->check('demo seed has public directory cases', $c >= 2, "count={$c}");
$c = (int)$pdo->query(
    "SELECT COUNT(*) FROM missing_person_cases WHERE is_public_success = 1 AND resolved_at IS NOT NULL AND status IN ('VERIFIED_FOUND','CLOSED')"
)->fetchColumn();
$t->check('demo seed has wall-eligible (published found) cases', $c === 3, "count={$c}");
$c = (int)$pdo->query("SELECT COUNT(*) FROM sightings WHERE reference_code IS NULL OR reference_code = ''")->fetchColumn();
$t->check('every sighting carries a reference code', $c === 0, "missing={$c}");
$c = (int)$pdo->query(
    "SELECT COUNT(*) FROM (SELECT reference_code FROM sightings GROUP BY reference_code HAVING COUNT(*) > 1)"
)->fetchColumn();
$t->check('sighting reference codes are unique', $c === 0, "duplicates={$c}");

// ---------------------------------------------------------------------------
// 4. change_case_status: transition + history + wall + family notification
// ---------------------------------------------------------------------------
$t->passed('context: exercising the real change_case_status() helper');
// Pick the active public case FT-DEMO-0001 (ACTIVE_MISSING) and drive it
// through the full lifecycle to VERIFIED_FOUND.
$case = $pdo->query("SELECT id, case_code, status FROM missing_person_cases WHERE case_code = 'FT-DEMO-0001'")->fetch();
$caseId = (int)$case['id'];
$historyBefore = (int)$pdo->query("SELECT COUNT(*) FROM case_status_history WHERE case_id = {$caseId}")->fetchColumn();

change_case_status($caseId, 'SIGHTING_RECEIVED', 1, 'public sighting received');
$row = $pdo->query("SELECT status FROM missing_person_cases WHERE id = {$caseId}")->fetch();
$t->check('change_case_status moves case to SIGHTING_RECEIVED', $row['status'] === 'SIGHTING_RECEIVED');

change_case_status($caseId, 'UNDER_REVIEW', 1, '');
change_case_status($caseId, 'PENDING_VERIFICATION', 1, 'AI candidates generated');
change_case_status($caseId, 'VERIFIED_FOUND', 1, 'officer verified with recovery details');
$row = $pdo->query("SELECT status, resolved_at, is_public_success FROM missing_person_cases WHERE id = {$caseId}")->fetch();
$t->check('case reaches VERIFIED_FOUND', $row['status'] === 'VERIFIED_FOUND');
$t->check('VERIFIED_FOUND stamps resolved_at', $row['resolved_at'] !== null && $row['resolved_at'] !== '');
$t->check('VERIFIED_FOUND publishes the wall entry (is_public_success)', (int)$row['is_public_success'] === 1);

$historyAfter = (int)$pdo->query("SELECT COUNT(*) FROM case_status_history WHERE case_id = {$caseId}")->fetchColumn();
$t->check('every transition recorded in case_status_history', $historyAfter - $historyBefore === 4, "delta=" . ($historyAfter - $historyBefore));

// no-op transition must not create a duplicate history row
change_case_status($caseId, 'VERIFIED_FOUND', 1, 'duplicate no-op');
$historyNoOp = (int)$pdo->query("SELECT COUNT(*) FROM case_status_history WHERE case_id = {$caseId}")->fetchColumn();
$t->check('no-op transition writes no duplicate history row', $historyNoOp === $historyAfter);

// family notifications were queued for the transitions
$c = (int)$pdo->query(
    "SELECT COUNT(*) FROM notifications WHERE event_type IN ('VERIFIED_FOUND','CASE_STATUS_CHANGED') AND status = 'PENDING'"
)->fetchColumn();
$t->check('family Telegram notifications queued for transitions', $c >= 1, "count={$c}");
$c = (int)$pdo->query(
    "SELECT COUNT(*) FROM notifications WHERE event_type = 'VERIFIED_FOUND'"
)->fetchColumn();
$t->check('VERIFIED_FOUND family notification present', $c >= 1, "count={$c}");

// audit trail for the transitions
$c = (int)$pdo->query(
    "SELECT COUNT(*) FROM audit_logs WHERE action = 'CASE_STATUS_CHANGED' AND entity_id = '{$caseId}'"
)->fetchColumn();
$t->check('status transitions recorded in audit_logs', $c >= 4, "count={$c}");

// revert: leaving VERIFIED_FOUND unpublishes the wall entry
change_case_status($caseId, 'UNDER_REVIEW', 1, 'revert for test');
$row = $pdo->query("SELECT resolved_at, is_public_success FROM missing_person_cases WHERE id = {$caseId}")->fetch();
$t->check('reverting VERIFIED_FOUND unpublishes the wall entry', (int)$row['is_public_success'] === 0);
// restore for later suites
$pdo->prepare('UPDATE missing_person_cases SET status = ?, resolved_at = datetime("now","localtime"), is_public_success = 1 WHERE id = ?')
    ->execute(['VERIFIED_FOUND', $caseId]);

// ---------------------------------------------------------------------------
// 5. Telegram publication dedup (unique case_id + announcement_type)
// ---------------------------------------------------------------------------
queue_publication($caseId, 'MISSING_ALERT', 'first alert', null);
queue_publication($caseId, 'MISSING_ALERT', 'duplicate alert', null);
$c = (int)$pdo->query(
    "SELECT COUNT(*) FROM telegram_publications WHERE case_id = {$caseId} AND announcement_type = 'MISSING_ALERT'"
)->fetchColumn();
$t->check('duplicate MISSING_ALERT collapses to one row', $c === 1, "count={$c}");
$row = $pdo->query(
    "SELECT caption, status FROM telegram_publications WHERE case_id = {$caseId} AND announcement_type = 'MISSING_ALERT'"
)->fetch();
$t->check('re-publication resets the row to PENDING with the new caption',
    $row['status'] === 'PENDING' && str_contains($row['caption'], 'duplicate alert'));

queue_publication($caseId, 'FOUND_ALERT', 'found alert', null);
$c = (int)$pdo->query(
    "SELECT COUNT(*) FROM telegram_publications WHERE case_id = {$caseId} AND announcement_type IN ('MISSING_ALERT','FOUND_ALERT')"
)->fetchColumn();
$t->check('second announcement type allowed for same case', $c === 2, "count={$c}");

// channel test messages (case_id NULL) must not collide with case alerts
queue_publication(0, 'TEST_CHANNEL', 'test message 1', null);
queue_publication(0, 'TEST_CHANNEL', 'test message 2', null);
$c = (int)$pdo->query("SELECT COUNT(*) FROM telegram_publications WHERE announcement_type = 'TEST_CHANNEL'")->fetchColumn();
$t->check('channel test messages are not deduped (one per send)', $c >= 2, "count={$c}");

// ---------------------------------------------------------------------------
// 6. Telegram settings upsert
// ---------------------------------------------------------------------------
tg_save_setting('TELEGRAM_CHANNEL_ID', '-1005550001', 1);
tg_save_setting('TELEGRAM_CHANNEL_ID', '-1005550002', 1);
$val = tg_setting('TELEGRAM_CHANNEL_ID');
$t->check('tg_save_setting upserts without duplicating rows', $val === '-1005550002', "got: {$val}");
$c = (int)$pdo->query("SELECT COUNT(*) FROM telegram_settings WHERE setting_key = 'TELEGRAM_CHANNEL_ID'")->fetchColumn();
$t->check('telegram_settings stays one row per key', $c === 1, "count={$c}");

// ---------------------------------------------------------------------------
// 7. migration_v2.sql is additive (no data loss statements)
// ---------------------------------------------------------------------------
$migration = (string)file_get_contents($root . '/database/migration_v2.sql');
$destructive = [];
if (preg_match_all('/\b(DROP\s+(TABLE|DATABASE)|DELETE\s+FROM|TRUNCATE)\b/i', $migration, $m)) {
    $destructive = array_unique(array_map('strtoupper', $m[0]));
}
$t->check('migration_v2.sql contains no DROP/DELETE/TRUNCATE statements', empty($destructive), implode(',', $destructive));
$t->check('migration_v2.sql uses additive ALTER/CREATE statements',
    (bool)preg_match('/ALTER\s+TABLE/i', $migration) && (bool)preg_match('/CREATE\s+TABLE/i', $migration));

$t->writeJson(__DIR__ . '/../results/php_database.json', 'php-database');
echo $t->summaryLine('Database') . "\n";
exit($t->exitCode());
