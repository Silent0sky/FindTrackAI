<?php
/**
 * FindTrack AI - authentication, RBAC and login throttling.
 */
declare(strict_types=1);

const ROLE_ADMIN                = 'ADMIN';
const ROLE_INVESTIGATION        = 'INVESTIGATION_OFFICER';
const ROLE_FAMILY               = 'FAMILY_MEMBER';

function client_ip(): string
{
    // Behind Cloudflare the real client IP arrives in CF-Connecting-IP
    return $_SERVER['HTTP_CF_CONNECTING_IP']
        ?? $_SERVER['HTTP_X_FORWARDED_FOR']
        ?? ($_SERVER['REMOTE_ADDR'] ?? '');
}

function audit_log(?int $userId, string $action, string $entityType = '', string $entityId = '', array $details = []): void
{
    try {
        $stmt = db()->prepare(
            'INSERT INTO audit_logs (user_id, action, entity_type, entity_id, details_json, ip_address)
             VALUES (?, ?, ?, ?, ?, ?)'
        );
        $stmt->execute([
            $userId,
            $action,
            $entityType,
            $entityId,
            json_encode($details, JSON_UNESCAPED_UNICODE),
            client_ip(),
        ]);
    } catch (Throwable $e) {
        error_log('[FindTrack] audit_log failed: ' . $e->getMessage());
    }
}

/** Count recent failed logins for a username OR an IP (15-minute window). */
function login_throttle_count(string $username, string $ip): int
{
    $stmt = db()->prepare(
        "SELECT COUNT(*) AS c FROM audit_logs
         WHERE action = 'LOGIN_FAIL' AND created_at > (NOW() - INTERVAL 15 MINUTE)
           AND (details_json LIKE ? OR ip_address = ?)"
    );
    $stmt->execute(['%"username":"' . $username . '"%', $ip]);
    return (int)($stmt->fetch()['c'] ?? 0);
}

function login(string $username, string $password): array
{
    $username = trim($username);
    $ip = client_ip();
    if ($username === '' || $password === '') {
        return [false, 'Please enter both username and password.'];
    }
    if (login_throttle_count($username, $ip) >= 5) {
        audit_log(null, 'LOGIN_BLOCKED', 'user', $username, ['username' => $username]);
        return [false, 'Too many failed attempts. Wait 15 minutes or ask the administrator to reset your password.'];
    }

    $stmt = db()->prepare('SELECT * FROM users WHERE username = ? LIMIT 1');
    $stmt->execute([$username]);
    $user = $stmt->fetch();

    if (!$user || !(int)$user['is_active'] || !password_verify($password, $user['password_hash'])) {
        audit_log($user['id'] ?? null, 'LOGIN_FAIL', 'user', $username, ['username' => $username]);
        usleep(400000); // small constant delay to blunt brute force
        return [false, 'Invalid username or password.'];
    }

    // Success: rotate the session id to prevent fixation, load roles
    session_regenerate_id(true);
    $_SESSION['user_id'] = (int)$user['id'];
    $_SESSION['username'] = $user['username'];
    $_SESSION['full_name'] = $user['full_name'];

    $roleStmt = db()->prepare(
        'SELECT r.name FROM user_roles ur JOIN roles r ON r.id = ur.role_id WHERE ur.user_id = ?'
    );
    $roleStmt->execute([$user['id']]);
    $_SESSION['roles'] = array_column($roleStmt->fetchAll(), 'name');

    db()->prepare('UPDATE users SET last_login_at = NOW() WHERE id = ?')->execute([$user['id']]);
    audit_log((int)$user['id'], 'LOGIN_OK', 'user', $username, []);
    return [true, ''];
}

function logout_user(): void
{
    $userId = $_SESSION['user_id'] ?? null;
    if ($userId) {
        audit_log((int)$userId, 'LOGOUT', 'user', $_SESSION['username'] ?? '', []);
    }
    $_SESSION = [];
    if (ini_get('session.use_cookies')) {
        $p = session_get_cookie_params();
        setcookie(session_name(), '', time() - 42000, $p['path'], $p['domain'], $p['secure'], $p['httponly']);
    }
    session_destroy();
}

function is_logged_in(): bool
{
    return isset($_SESSION['user_id']);
}

function current_user_id(): ?int
{
    return isset($_SESSION['user_id']) ? (int)$_SESSION['user_id'] : null;
}

function current_roles(): array
{
    return $_SESSION['roles'] ?? [];
}

function has_role(string $role): bool
{
    return in_array($role, current_roles(), true);
}

/** Redirect to login when not authenticated (guards every internal page). */
function require_login(): void
{
    if (!is_logged_in()) {
        header('Location: ' . app_base_url() . '/login.php');
        exit;
    }
}

/** Redirect when none of the given roles apply. */
function require_role(string ...$roles): void
{
    require_login();
    foreach ($roles as $r) {
        if (has_role($r)) {
            return;
        }
    }
    http_response_code(403);
    exit('403 - You do not have permission to access this page.');
}

/** Case-level authorization: admin = all, officer = assigned, family = linked. */
function can_access_case(int $caseId, ?int &$case = null): bool
{
    if (!is_logged_in()) {
        return false;
    }
    static $cache = [];
    $key = $caseId . ':' . current_user_id();
    if (isset($cache[$key])) {
        $case = $cache[$key]['case'];
        return $cache[$key]['ok'];
    }
    $stmt = db()->prepare('SELECT * FROM missing_person_cases WHERE id = ? LIMIT 1');
    $stmt->execute([$caseId]);
    $row = $stmt->fetch();
    $ok = false;
    if ($row) {
        if (has_role(ROLE_ADMIN)) {
            $ok = true;
        } elseif (has_role(ROLE_INVESTIGATION) && (int)$row['assigned_officer'] === current_user_id()) {
            $ok = true;
        } elseif (has_role(ROLE_FAMILY)) {
            $f = db()->prepare('SELECT 1 FROM family_case_links WHERE case_id = ? AND user_id = ? LIMIT 1');
            $f->execute([$caseId, current_user_id()]);
            $ok = (bool)$f->fetch();
        }
    }
    $cache[$key] = ['ok' => $ok, 'case' => $row ?: null];
    $case = $row ?: null;
    return $ok;
}
