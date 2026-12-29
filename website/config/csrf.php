<?php
/**
 * FindTrack AI - CSRF protection (per-session token, rotated on login).
 * Accepted from the "csrf_token" field or the "X-CSRF-Token" header (AJAX).
 */
declare(strict_types=1);

function csrf_token(): string
{
    if (empty($_SESSION['csrf_token'])) {
        $_SESSION['csrf_token'] = bin2hex(random_bytes(32));
    }
    return $_SESSION['csrf_token'];
}

function csrf_field(): string
{
    return '<input type="hidden" name="csrf_token" value="' . htmlspecialchars(csrf_token()) . '">';
}

function csrf_validate(): void
{
    $supplied = $_POST['csrf_token'] ?? ($_SERVER['HTTP_X_CSRF_TOKEN'] ?? '');
    $expected = $_SESSION['csrf_token'] ?? '';
    if ($expected === '' || !is_string($supplied) || !hash_equals($expected, $supplied)) {
        http_response_code(403);
        exit('Invalid or missing CSRF token. Reload the page and try again.');
    }
}
