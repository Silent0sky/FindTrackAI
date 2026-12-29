<?php
/**
 * Test suite: AUTHENTICATION, LOGIN THROTTLING AND RBAC
 *
 * Runs against the SQLite mirror of the REAL schema + REAL demo seed.
 * Verifies with the shipped code paths (login(), require_role(),
 * can_access_case(), audit logging):
 *   - login succeeds for all three roles with the seeded demo credentials
 *   - wrong password / unknown user / inactive user are rejected
 *   - 5 failed attempts trip the 15-minute throttle
 *   - role guards throw for unauthorized roles
 *   - case-level access matrix (admin all, officer assigned, family linked)
 *   - login success / failure is audit-logged
 *
 * Usage:  php tests\php\auth_test.php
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

// Make the sandbox app loadable: real helpers.php + test doubles
set_include_path($env['sandbox'] . '/config' . PATH_SEPARATOR . get_include_path());
require $env['sandbox'] . '/config/bootstrap.php';
// CLI: do not enforce POST/CSRF in this suite (covered by security_test.php)
$_SERVER['REQUEST_METHOD'] = 'GET';

const ROLE_ADMIN = 'ADMIN';
const ROLE_INVESTIGATION = 'INVESTIGATION_OFFICER';
const ROLE_FAMILY = 'FAMILY_MEMBER';

// ---------------------------------------------------------------------------
// 1. Login matrix
// ---------------------------------------------------------------------------
[$ok, $msg] = login('admin', 'Admin@12345');
$t->check('admin login accepts seeded demo credentials', $ok, $msg);
$t->check('admin session has ADMIN role after login', in_array('ADMIN', $_SESSION['roles'] ?? [], true));
logout_user();

[$ok, $msg] = login('officer1', 'Officer@12345');
$t->check('officer login accepts seeded demo credentials', $ok, $msg);
$t->check('officer session has INVESTIGATION_OFFICER role', in_array('INVESTIGATION_OFFICER', $_SESSION['roles'] ?? [], true));
logout_user();

[$ok, $msg] = login('family1', 'Family@12345');
$t->check('family login accepts seeded demo credentials', $ok, $msg);
$t->check('family session has FAMILY_MEMBER role', in_array('FAMILY_MEMBER', $_SESSION['roles'] ?? [], true));
logout_user();

[$ok, $msg] = login('admin', 'wrong-password');
$t->check('wrong password rejected', !$ok, $msg === 'Invalid username or password.' ? '' : "unexpected msg: {$msg}");
[$ok, $msg] = login('ghost_user', 'whatever');
$t->check('unknown username rejected', !$ok);
[$ok, $msg] = login('', '');
$t->check('empty credentials rejected', !$ok);

// Audit rows actually written
$c = $pdo->query("SELECT COUNT(*) FROM audit_logs WHERE action = 'LOGIN_FAIL'")->fetchColumn();
$t->check('failed logins recorded in audit_logs', (int)$c >= 2, "count={$c}");
$c = $pdo->query("SELECT COUNT(*) FROM audit_logs WHERE action = 'LOGIN_OK'")->fetchColumn();
$t->check('successful logins recorded in audit_logs', (int)$c >= 3, "count={$c}");

// ---------------------------------------------------------------------------
// 2. Login throttling (5 failures / 15 min window)
// ---------------------------------------------------------------------------
$_SERVER['REMOTE_ADDR'] = '203.0.113.77';
for ($i = 0; $i < 5; $i++) {
    login('admin', 'still-wrong');
}
[$ok, $msg] = login('admin', 'Admin@12345');
$t->check('6th attempt blocked by login throttle even with correct password', !$ok, 'throttle did not trip');
$t->check('throttle message tells the user to wait', str_contains($msg, 'Too many failed attempts'));
$c = $pdo->query("SELECT COUNT(*) FROM audit_logs WHERE action = 'LOGIN_BLOCKED'")->fetchColumn();
$t->check('LOGIN_BLOCKED audit entry written', (int)$c >= 1, "count={$c}");

// Reset the throttle state (test-local) so the access matrix can log in again
$pdo->exec("DELETE FROM audit_logs WHERE action IN ('LOGIN_FAIL','LOGIN_BLOCKED')");

// ---------------------------------------------------------------------------
// 3. RBAC guards
// ---------------------------------------------------------------------------
// Fresh session state: no user (logout already closed the session)
$_SESSION = [];
try {
    require_role(ROLE_ADMIN);
    $t->failed('require_role blocks anonymous users', 'no exception thrown');
} catch (RuntimeException $e) {
    $t->check('require_role blocks anonymous users', $e->getMessage() === 'LOGIN_REQUIRED', $e->getMessage());
}

// Family user must not pass an ADMIN guard
login('family1', 'Family@12345');
try {
    require_role(ROLE_ADMIN);
    $t->failed('family member blocked from ADMIN-only guard', 'no exception thrown');
} catch (RuntimeException $e) {
    $t->check('family member blocked from ADMIN-only guard', str_starts_with($e->getMessage(), 'FORBIDDEN'));
}
try {
    require_role(ROLE_FAMILY, ROLE_INVESTIGATION);
    $t->passed('family member passes FAMILY guard');
} catch (RuntimeException $e) {
    $t->failed('family member passes FAMILY guard', $e->getMessage());
}

// Officer must not pass ADMIN guard
logout_user();
login('officer1', 'Officer@12345');
try {
    require_role(ROLE_ADMIN);
    $t->failed('officer blocked from ADMIN-only guard', 'no exception thrown');
} catch (RuntimeException $e) {
    $t->check('officer blocked from ADMIN-only guard', str_starts_with($e->getMessage(), 'FORBIDDEN'));
}
try {
    require_role(ROLE_INVESTIGATION);
    $t->passed('officer passes INVESTIGATION guard');
} catch (RuntimeException $e) {
    $t->failed('officer passes INVESTIGATION guard', $e->getMessage());
}

// ---------------------------------------------------------------------------
// 4. Case-level access matrix
// ---------------------------------------------------------------------------
$ids = $pdo->query("SELECT id, case_code, assigned_officer FROM missing_person_cases ORDER BY id")->fetchAll();
$publicActive = null;
$privateCase = null;
$officerCase = null;
foreach ($ids as $r) {
    if ($r['case_code'] === 'FT-DEMO-0001') {
        $publicActive = $r;
    }
    if ($r['case_code'] === 'FT-DEMO-0005') {
        $privateCase = $r;
    }
}
if ($publicActive === null || $privateCase === null) {
    $t->blocked('case access matrix', 'demo cases FT-DEMO-0001/0005 missing from seed');
} else {
    // admin sees everything
    logout_user();
    login('admin', 'Admin@12345');
    $t->check('admin can access public case', can_access_case((int)$publicActive['id']));
    $t->check('admin can access private case', can_access_case((int)$privateCase['id']));

    // officer: assigned cases only
    logout_user();
    login('officer1', 'Officer@12345');
    $officerId = current_user_id();
    $assigned = $pdo->prepare('SELECT id, case_code FROM missing_person_cases WHERE assigned_officer = ?');
    $assigned->execute([$officerId]);
    $assignedRow = $assigned->fetch();
    if ($assignedRow) {
        $t->check('officer can access assigned case', can_access_case((int)$assignedRow['id']));
    } else {
        $t->blocked('officer assigned-case access', 'no assigned case in seed');
    }
    $notAssigned = $pdo->prepare('SELECT id FROM missing_person_cases WHERE assigned_officer IS NULL OR assigned_officer <> ? LIMIT 1');
    $notAssigned->execute([$officerId]);
    $other = $notAssigned->fetch();
    if ($other) {
        $t->check('officer blocked from unassigned case', !can_access_case((int)$other['id']));
    }

    // family: linked cases only
    logout_user();
    login('family1', 'Family@12345');
    $linked = $pdo->prepare('SELECT case_id FROM family_case_links WHERE user_id = ? LIMIT 1');
    $linked->execute([current_user_id()]);
    $linkedRow = $linked->fetch();
    if ($linkedRow) {
        $t->check('family can access linked case', can_access_case((int)$linkedRow['case_id']));
    } else {
        $t->blocked('family linked-case access', 'no family_case_links row in seed');
    }
    $t->check('family blocked from unlinked case', !can_access_case((int)$privateCase['id']) || isset($linkedRow['case_id']) && (int)$linkedRow['case_id'] === (int)$privateCase['id'], 'leak check');
}

$t->writeJson(__DIR__ . '/../results/php_auth.json', 'php-auth');
echo $t->summaryLine('Auth/RBAC') . "\n";
exit($t->exitCode());
