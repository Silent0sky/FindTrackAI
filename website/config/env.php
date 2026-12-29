<?php
/**
 * FindTrack AI - .env reader (C:\FindTrackAI\config\.env)
 * Same file is shared by PHP, the Python AI service and the Telegram bot.
 */
declare(strict_types=1);

function env_file_path(): string
{
    // website/config/env.php -> project root is two levels up
    return dirname(__DIR__, 2) . DIRECTORY_SEPARATOR . 'config' . DIRECTORY_SEPARATOR . '.env';
}

function load_env(): void
{
    static $loaded = false;
    if ($loaded) {
        return;
    }
    $loaded = true;
    $path = env_file_path();
    if (!is_file($path)) {
        return; // installer creates it; pages surface a friendly error when needed
    }
    $lines = file($path, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES) ?: [];
    foreach ($lines as $line) {
        $line = trim($line);
        if ($line === '' || $line[0] === '#' || !str_contains($line, '=')) {
            continue;
        }
        [$key, $value] = explode('=', $line, 2);
        $key = trim($key);
        $value = trim($value);
        // strip surrounding quotes if present
        if (strlen($value) >= 2 && (($value[0] === '"' && str_ends_with($value, '"')) || ($value[0] === "'" && str_ends_with($value, "'")))) {
            $value = substr($value, 1, -1);
        }
        if (!array_key_exists($key, $_ENV)) {
            $_ENV[$key] = $value;
            putenv("$key=$value");
        }
    }
}

function env(string $key, string $default = ''): string
{
    load_env();
    $value = $_ENV[$key] ?? getenv($key);
    return ($value === false || $value === null || $value === '') ? $default : (string)$value;
}

function env_int(string $key, int $default): int
{
    $v = env($key, '');
    return $v === '' ? $default : (int)$v;
}
