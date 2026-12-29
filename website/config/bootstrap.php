<?php
/**
 * FindTrack AI - application bootstrap. Every page requires this file first.
 * Responsibilities: environment, secure session, DB, auth, CSRF, helpers, AI client.
 */
declare(strict_types=1);

define('BASE_PATH', dirname(__DIR__, 2));            // C:\FindTrackAI
define('WEBSITE_PATH', BASE_PATH . DIRECTORY_SEPARATOR . 'website');
define('STORAGE_PATH', BASE_PATH . DIRECTORY_SEPARATOR . 'storage');
define('PRIVATE_PATH', STORAGE_PATH . DIRECTORY_SEPARATOR . 'private');

require_once __DIR__ . '/env.php';

// ---------------------------------------------------------------------------
// Error handling: log to storage/logs/php-error.log, never show to visitors
// ---------------------------------------------------------------------------
error_reporting(E_ALL);
ini_set('display_errors', '0');
ini_set('log_errors', '1');
ini_set('error_log', STORAGE_PATH . DIRECTORY_SEPARATOR . 'logs' . DIRECTORY_SEPARATOR . 'php-error.log');

// Fail fast with a clear message when the installer has not run yet
if (!is_file(env_file_path())) {
    http_response_code(503);
    exit('FindTrack AI is not configured yet. Run C:\FindTrackAI\scripts\install.bat first '
        . '(it creates config\.env from config\.env.example).');
}

// ---------------------------------------------------------------------------
// Secure session cookies
// ---------------------------------------------------------------------------
if (session_status() !== PHP_SESSION_ACTIVE) {
    ini_set('session.use_strict_mode', '1');
    ini_set('session.cookie_httponly', '1');
    ini_set('session.cookie_samesite', 'Lax');
    ini_set('session.use_only_cookies', '1');
    // When accessed through the Cloudflare tunnel (HTTPS) mark the cookie secure
    if ((($_SERVER['HTTPS'] ?? '') === 'on') || (($_SERVER['HTTP_X_FORWARDED_PROTO'] ?? '') === 'https')) {
        ini_set('session.cookie_secure', '1');
    }
    session_name('FINDTRACKSESS');
    session_start();
}

require_once __DIR__ . '/database.php';
require_once __DIR__ . '/csrf.php';
require_once __DIR__ . '/auth.php';
require_once __DIR__ . '/helpers.php';
require_once __DIR__ . '/ai_client.php';

// ---------------------------------------------------------------------------
// Enforce CSRF token on every state-changing request
// ---------------------------------------------------------------------------
if (($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'POST') {
    $contentType = $_SERVER['CONTENT_TYPE'] ?? '';
    // JSON bodies (e.g. the sendBeacon session-end call) cannot carry form
    // fields or custom headers; those endpoints validate the token from the
    // parsed JSON themselves.
    if (stripos($contentType, 'application/json') === false) {
        csrf_validate(); // exits with 403 on missing/invalid token
    }
}
