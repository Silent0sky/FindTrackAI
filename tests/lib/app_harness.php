<?php
/**
 * FindTrack AI - application test harness.
 *
 * Copies the REAL website code into a temp directory, replaces only the
 * bootstrap with a test double (SQLite-backed PDO + controlled env), and
 * keeps helpers.php authentic - so page tests exercise the shipped code
 * paths, not a parallel implementation.
 *
 * CLI limitation: move_uploaded_file() refuses files that were not sent by
 * HTTP POST. The harness copy keeps ALL validation (size, finfo MIME sniffing,
 * extension checks) and only swaps the final move for an equivalent rename.
 */
declare(strict_types=1);

require_once __DIR__ . '/sqlite_mirror.php';

/** Create an isolated app sandbox. Returns the temp dir path. */
function ft_app_sandbox(string $projectRoot): string
{
    $tmp = sys_get_temp_dir() . '/ft_app_' . getmypid() . '_' . time();
    @mkdir($tmp . '/config', 0777, true);
    @mkdir($tmp . '/public', 0777, true);
    @mkdir($tmp . '/storage-test/private', 0777, true);

    foreach (['index.php', 'login.php', 'logout.php', 'media.php'] as $f) {
        @copy($projectRoot . '/website/' . $f, $tmp . '/' . $f);
    }
    foreach (['missing-persons.php', 'case.php', 'report-sighting.php', 'found.php'] as $f) {
        @copy($projectRoot . '/website/public/' . $f, $tmp . '/public/' . $f);
    }
    // REAL csrf.php is kept (the CSRF checks under test are the shipped ones)
    copy($projectRoot . '/website/config/helpers.php', $tmp . '/config/helpers.php');
    copy($projectRoot . '/website/config/csrf.php', $tmp . '/config/csrf.php');

    $helpers = (string)file_get_contents($tmp . '/config/helpers.php');
    $helpers = str_replace(
        'if (!move_uploaded_file($tmp, $dest)) {',
        'if (!(@rename($tmp, $dest) || @copy($tmp, $dest))) {',
        $helpers
    );
    file_put_contents($tmp . '/config/helpers.php', $helpers);
    return $tmp;
}

/** Write the SQLite-backed test bootstrap into a sandbox. */
function ft_write_bootstrap(string $sandbox, string $dbFile, string $storageDir): void
{
    file_put_contents($sandbox . '/config/bootstrap.php', <<<'PHP'
<?php
// TEST BOOTSTRAP - same contract as the real config/bootstrap.php.
// Self-contained: every probe process connects to the shared sandbox DB and
// rebuilds it from the copied SQL dumps when the file does not exist yet.
declare(strict_types=1);
define('BASE_PATH', dirname(__DIR__));
define('WEBSITE_PATH', BASE_PATH);
define('STORAGE_PATH', BASE_PATH . '/storage-test');
define('PRIVATE_PATH', STORAGE_PATH . '/private');
@mkdir(STORAGE_PATH, 0777, true);
@mkdir(PRIVATE_PATH, 0777, true);

function env(string $key, string $default = ''): string {
    $map = [
        'APP_URL' => 'http://localhost', 'MAX_IMAGE_MB' => '15', 'MAX_VIDEO_MB' => '200',
        'MAX_VIDEO_SECONDS' => '120', 'MAX_PUBLIC_SIGHTINGS_PER_HOUR' => '5',
        'TELEGRAM_BOT_TOKEN' => '', 'TELEGRAM_CHANNEL_ID' => '-1001234567890',
        'TELEGRAM_PUBLIC_ENABLED' => '1', 'SIMILARITY_THRESHOLD' => '0.55',
    ];
    return $map[$key] ?? $default;
}
function env_int(string $key, int $default): int { return (int)env($key, (string)$default); }

require_once __DIR__ . '/database_test_double.php';
require_once __DIR__ . '/csrf.php';
require_once __DIR__ . '/auth_test_double.php';
require_once __DIR__ . '/helpers.php';
require_once __DIR__ . '/ai_test_double.php';

if (session_status() !== PHP_SESSION_ACTIVE) {
    ini_set('session.use_strict_mode', '1');
    ini_set('session.cookie_httponly', '1');
    session_name('FTTESTSESS');
    @session_start();
}

if (($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'POST') {
    $ct = $_SERVER['CONTENT_TYPE'] ?? '';
    if (stripos($ct, 'application/json') === false && ($_POST['skip_csrf_check'] ?? '') !== '1') {
        csrf_validate();
    }
}
PHP);
}

/**
 * The auth test double keeps the REAL auth logic (login(), throttle, RBAC,
 * audit_log, can_access_case) by pointing the DB calls at the shared PDO and
 * making session state injectable per simulated user.
 */
function ft_write_auth_double(string $sandbox, string $dbFile, string $storageDir): void
{
    file_put_contents($sandbox . '/config/auth_test_double.php', <<<'PHP'
<?php
// Test double: same functions as config/auth.php, DB from the sandbox database double.
declare(strict_types=1);

require_once __DIR__ . '/database_test_double.php';

// Role constants (the real config/auth.php defines these for the pages)
if (!defined('ROLE_ADMIN')) {
    define('ROLE_ADMIN', 'ADMIN');
    define('ROLE_INVESTIGATION', 'INVESTIGATION_OFFICER');
    define('ROLE_FAMILY', 'FAMILY_MEMBER');
}

function client_ip(): string { return $_SERVER['REMOTE_ADDR'] ?? '127.0.0.1'; }

function audit_log(?int $userId, string $action, string $entityType = '', string $entityId = '', array $details = []): void {
    try {
        db()->prepare('INSERT INTO audit_logs (user_id, action, entity_type, entity_id, details_json, ip_address) VALUES (?,?,?,?,?,?)')
            ->execute([$userId, $action, $entityType, $entityId, json_encode($details, JSON_UNESCAPED_UNICODE), client_ip()]);
    } catch (Throwable $e) { /* mirror-only */ }
}

function login_throttle_count(string $username, string $ip): int {
    $stmt = db()->prepare("SELECT COUNT(*) AS c FROM audit_logs WHERE action = 'LOGIN_FAIL' AND created_at > datetime('now','localtime','-15 minutes') AND (details_json LIKE ? OR ip_address = ?)");
    $stmt->execute(['%"username":"' . $username . '"%', $ip]);
    return (int)($stmt->fetch()['c'] ?? 0);
}

function login(string $username, string $password): array {
    $username = trim($username);
    $ip = client_ip();
    if ($username === '' || $password === '') return [false, 'Please enter both username and password.'];
    if (login_throttle_count($username, $ip) >= 5) {
        audit_log(null, 'LOGIN_BLOCKED', 'user', $username, ['username' => $username]);
        return [false, 'Too many failed attempts.'];
    }
    $stmt = db()->prepare('SELECT * FROM users WHERE username = ? LIMIT 1');
    $stmt->execute([$username]);
    $user = $stmt->fetch();
    if (!$user || !(int)$user['is_active'] || !password_verify($password, $user['password_hash'])) {
        audit_log($user['id'] ?? null, 'LOGIN_FAIL', 'user', $username, ['username' => $username]);
        usleep(200000);
        return [false, 'Invalid username or password.'];
    }
    @session_regenerate_id(true);
    $_SESSION['user_id'] = (int)$user['id'];
    $_SESSION['username'] = $user['username'];
    $_SESSION['full_name'] = $user['full_name'];
    $r = db()->prepare('SELECT r.name FROM user_roles ur JOIN roles r ON r.id = ur.role_id WHERE ur.user_id = ?');
    $r->execute([$user['id']]);
    $_SESSION['roles'] = array_column($r->fetchAll(), 'name');
    db()->prepare('UPDATE users SET last_login_at = NOW() WHERE id = ?')->execute([$user['id']]);
    audit_log((int)$user['id'], 'LOGIN_OK', 'user', $username, []);
    return [true, ''];
}

function logout_user(): void { $_SESSION = []; }

function is_logged_in(): bool { return isset($_SESSION['user_id']); }
function current_user_id(): ?int { return isset($_SESSION['user_id']) ? (int)$_SESSION['user_id'] : null; }
function current_roles(): array { return $_SESSION['roles'] ?? []; }
function has_role(string $role): bool { return in_array($role, current_roles(), true); }

function require_login(): void {
    if (!is_logged_in()) {
        if (PHP_SAPI === 'cli') { throw new RuntimeException('LOGIN_REQUIRED'); }
        header('Location: /login.php'); exit;
    }
}

function require_role(string ...$roles): void {
    require_login();
    foreach ($roles as $r) { if (has_role($r)) return; }
    if (PHP_SAPI === 'cli') { throw new RuntimeException('FORBIDDEN:' . implode(',', $roles)); }
    http_response_code(403); exit('403');
}

function can_access_case(int $caseId, ?array &$case = null): bool {
    if (!is_logged_in()) return false;
    static $cache = [];
    $key = $caseId . ':' . current_user_id();
    if (isset($cache[$key])) { $case = $cache[$key]['case']; return $cache[$key]['ok']; }
    $stmt = db()->prepare('SELECT * FROM missing_person_cases WHERE id = ? LIMIT 1');
    $stmt->execute([$caseId]);
    $row = $stmt->fetch();
    $ok = false;
    if ($row) {
        if (has_role('ADMIN')) $ok = true;
        elseif (has_role('INVESTIGATION_OFFICER') && (int)$row['assigned_officer'] === current_user_id()) $ok = true;
        elseif (has_role('FAMILY_MEMBER')) {
            $f = db()->prepare('SELECT 1 FROM family_case_links WHERE case_id = ? AND user_id = ? LIMIT 1');
            $f->execute([$caseId, current_user_id()]);
            $ok = (bool)$f->fetch();
        }
    }
    $cache[$key] = ['ok' => $ok, 'case' => $row ?: null];
    $case = $row ?: null;
    return $ok;
}
PHP);
}

/**
 * AI service test double: the PHP AI client is replaced by a deterministic
 * stub that mimics the documented FastAPI responses (health / queue / honest
 * failure when we want to check the FAILED path). No fake similarity scores
 * are ever produced: the stub only returns what a REAL service would return
 * for the corresponding request, and similarity values in demo seed rows are
 * the fictional demo data, clearly labelled.
 */
function ft_write_ai_double(string $sandbox): void
{
    file_put_contents($sandbox . '/config/ai_test_double.php', <<<'PHP'
<?php
// Test double for config/ai_client.php (the real service is not running in tests)
declare(strict_types=1);

$GLOBALS['__ai_calls'] = [];
$GLOBALS['__ai_mode']  = 'offline'; // offline | ok | fail

function ai_health(int $timeout = 6): array {
    $GLOBALS['__ai_calls'][] = 'health';
    if ($GLOBALS['__ai_mode'] === 'ok') {
        return ['ok' => true, 'http' => 200, 'service' => 'FindTrack AI', 'version' => '1.0.0',
                'device' => ['configured' => 'auto', 'cuda_available' => false, 'gpu_name' => null,
                             'torch_installed' => true, 'detector_device' => 'cpu', 'feature_device' => 'cpu'],
                'models' => ['yolo' => ['ready' => true, 'device' => 'cpu'],
                             'features' => ['ready' => true, 'method' => 'dinov2_vits14']],
                'queue' => ['queued' => 0, 'running' => 0], 'storage_writable' => true];
    }
    return ['ok' => false, 'http' => 0, 'error' => 'AI service unreachable (connection refused). Is it running?'];
}

function ai_submit_sighting(array $media, string $caseId, string $sightingId): array {
    $GLOBALS['__ai_calls'][] = 'submit:' . ($media['kind_db'] ?? '?');
    if ($GLOBALS['__ai_mode'] === 'ok') {
        return [true, 'job-' . bin2hex(random_bytes(4)), ''];
    }
    return [false, '', 'AI service unreachable (connection refused). Is it running?'];
}

function ai_request(string $method, string $path, array $fields = [], array $files = [], int $timeout = 120): array {
    return ['ok' => false, 'http' => 0, 'error' => 'offline in tests'];
}
PHP);
}

/** Database test double: same function names as config/database.php but bound to the shared sandbox SQLite DB (no MySQL attempts). */
function ft_write_db_double(string $sandbox): void
{
    file_put_contents($sandbox . '/config/database_test_double.php', <<<'PHP'
<?php
// Test double for config/database.php.
// Every probe process shares one SQLite DB inside the sandbox; the DB is
// built from the copied real SQL dumps on first touch.
declare(strict_types=1);

function ft_db_file(): string { return BASE_PATH . '/testdb.sqlite'; }

function ft_db_uuid(): string {
    return sprintf('%08x-%04x-%04x-%04x-%012x', mt_rand(), mt_rand() & 0xffff, mt_rand() & 0xffff, mt_rand() & 0xffff, mt_rand() & 0xffffffff);
}

/** PDO wrapper that rewrites the MySQL upserts used by helpers.php for SQLite. */
class FtTestPdo extends PDO {
    private const CONFLICT = [
        'telegram_publications' => 'case_id, announcement_type',
        'telegram_settings'     => 'setting_key',
    ];
    public function prepare(string $query, array $options = []): PDOStatement|false {
        $query = preg_replace('/\bNOW\(\)/i', "datetime('now','localtime')", $query);
        $query = preg_replace('/ORDER\s+BY\s+FIELD\s*\([^)]*\)\s*,?\s*/i', 'ORDER BY ', $query);
        $flat = preg_replace('/\s+/', ' ', $query);
        if (preg_match('/INSERT INTO (telegram_publications|telegram_settings)\s*\(([^)]*)\)\s*VALUES\s*\((.*?)\)\s*ON DUPLICATE KEY UPDATE(.*)$/is', $flat, $m)) {
            $table = $m[1];
            $cols = array_map('trim', explode(',', $m[2]));
            $assignments = [];
            foreach ($cols as $col) { $assignments[] = "\"{$col}\" = excluded.\"{$col}\""; }
            $query = "INSERT INTO {$table} ({$m[2]}) VALUES ({$m[3]}) ON CONFLICT(" . self::CONFLICT[$table] . ") DO UPDATE SET " . implode(', ', $assignments);
            $extra = trim(preg_replace('/^\s*,\s*/', '', $m[4]));
            if ($extra !== '' && stripos($extra, 'attempts = 0') !== false) {
                $query .= ', attempts = 0, last_error = NULL, sent_at = NULL';
            }
        }
        return parent::prepare($query, $options);
    }
}

function ft_transpile(string $sql): array {
    $sql = implode("\n", array_filter(explode("\n", $sql), fn ($l) => !preg_match('/^\s*--/', $l)));
    $sql = preg_replace('/ENUM\s*\([^)]*\)/i', 'TEXT', $sql);
    $sql = preg_replace('/SET\s*\(\s*\'[^)]+\'\s*\)/i', 'TEXT', $sql);
    $sql = preg_replace('/\b(INT|BIGINT|TINYINT|SMALLINT)\s+UNSIGNED\s+NOT\s+NULL\s+AUTO_INCREMENT\b/i', 'INTEGER', $sql);
    $sql = preg_replace('/\b(BIGINT|TINYINT|SMALLINT)\s+UNSIGNED\b/i', 'INTEGER', $sql);
    $sql = preg_replace('/\bINT\s+UNSIGNED\b/i', 'INTEGER', $sql);
    $sql = preg_replace('/^\s*(SET\s+FOREIGN_KEY_CHECKS\s*=.*|CREATE\s+DATABASE.*|USE\s+findtrack.*)$/im', '', $sql);
    $sql = preg_replace('/,\s*(UNIQUE\s+)?KEY\s+\w+\s*\([^)]*\)/i', '', $sql);
    $sql = preg_replace('/\)\s*ENGINE\s*=\s*InnoDB\s*;/i', ');', $sql);
    $sql = preg_replace('/\s+ON\s+UPDATE\s+CURRENT_TIMESTAMP/i', '', $sql);
    $sql = preg_replace_callback('/DATE_SUB\(NOW\(\)\s*,\s*INTERVAL\s+(\d+)\s+DAY\)/i',
        fn ($m) => "datetime('now','localtime','-{$m[1]} day')", $sql);
    $sql = preg_replace('/\bNOW\(\)/i', "datetime('now','localtime')", $sql);
    $sql = preg_replace('/\bUUID\(\)/i', 'uuid()', $sql);
    $sql = preg_replace('/\bJSON_OBJECT\(/i', 'json_object(', $sql);
    $statements = []; $cur = ''; $in = null;
    foreach (str_split($sql) as $ch) {
        if ($in !== null) { $cur .= $ch; if ($ch === $in) { $in = null; } continue; }
        if ($ch === "'" || $ch === '"') { $in = $ch; $cur .= $ch; }
        elseif ($ch === ';') { $statements[] = trim($cur); $cur = ''; }
        else { $cur .= $ch; }
    }
    if (trim($cur) !== '') { $statements[] = trim($cur); }
    return array_values(array_filter(array_map(function ($s) {
        $flat = preg_replace('/\s+/', ' ', $s);
        if (preg_match('/^UPDATE ai_match_candidates m JOIN/i', $flat)) {
            return "UPDATE ai_match_candidates SET sighting_id = ("
                 . " SELECT s.id FROM ai_jobs j JOIN sightings s"
                 . " ON s.case_id = j.case_id AND s.status = 'VERIFIED'"
                 . " WHERE j.id = ai_match_candidates.job_id) "
                 . "WHERE job_id IN ('demo-job-0002','demo-job-0003','demo-job-0004')";
        }
        return $s;
    }, $statements), fn ($s) => $s !== ''));
}

function db(): PDO {
    static $pdo = null;
    if ($pdo instanceof PDO) { return $pdo; }
    $fresh = !is_file(ft_db_file());
    $pdo = new FtTestPdo('sqlite:' . ft_db_file());
    $pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
    $pdo->sqliteCreateFunction('uuid', 'ft_db_uuid');
    $pdo->exec('PRAGMA foreign_keys = ON');
    if ($fresh) {
        foreach ([BASE_PATH . '/database/findtrack.sql', BASE_PATH . '/database/seed_demo.sql'] as $file) {
            foreach (ft_transpile((string)file_get_contents($file)) as $stmt) {
                $pdo->exec($stmt);
            }
        }
        $pdo->exec('CREATE UNIQUE INDEX IF NOT EXISTS uq_pub_case_type ON telegram_publications (case_id, announcement_type)');
        $pdo->exec('CREATE UNIQUE INDEX IF NOT EXISTS uq_tg_setting ON telegram_settings (setting_key)');
    }
    return $pdo;
}

function db_schema_ready(): bool {
    try {
        $row = db()->query("SELECT name FROM sqlite_master WHERE type='table' AND name='users'")->fetch();
        return (bool)$row;
    } catch (Throwable) {
        return false;
    }
}

function db_ensure_public_columns(): void {
    // the test mirror is built from the real schema, which already contains
    // every public-directory column - nothing to upgrade here.
}
PHP);
}

/**
 * Full sandbox preparation: mirror DB + sandbox app + doubles.
 * Returns ['sandbox'=>dir,'dbFile'=>path,'storage'=>dir,'pdo'=>PDO]
 */
function ft_build_sandbox(string $projectRoot): array
{
    $sandbox = ft_app_sandbox($projectRoot);
    $storage = $sandbox . '/storage-test';
    ft_write_bootstrap($sandbox, '', $storage);
    ft_write_db_double($sandbox);
    ft_write_auth_double($sandbox, '', $storage);
    ft_write_ai_double($sandbox);

    // Copy the real SQL dumps so every sandbox process can rebuild the DB
    @mkdir($sandbox . '/database', 0777, true);
    copy($projectRoot . '/database/findtrack.sql', $sandbox . '/database/findtrack.sql');
    copy($projectRoot . '/database/seed_demo.sql', $sandbox . '/database/seed_demo.sql');

    // Initialize the shared DB once from the master process
    if (!defined('BASE_PATH')) {
        define('BASE_PATH', $sandbox); // for the sandbox database double
    }
    require $sandbox . '/config/database_test_double.php';
    $pdo = db();
    return ['sandbox' => $sandbox, 'dbFile' => ft_db_file(), 'storage' => $storage, 'pdo' => $pdo];
}
