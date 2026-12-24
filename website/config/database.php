<?php
/**
 * FindTrack AI - PDO MySQL connection (single shared instance).
 */
declare(strict_types=1);

function db(): PDO
{
    static $pdo = null;
    if ($pdo instanceof PDO) {
        return $pdo;
    }
    $host = env('DB_HOST', '127.0.0.1');
    $port = env('DB_PORT', '3306');
    $name = env('DB_NAME', 'findtrack');
    $dsn = "mysql:host={$host};port={$port};dbname={$name};charset=utf8mb4";
    try {
        $pdo = new PDO($dsn, env('DB_USER', 'root'), env('DB_PASSWORD', ''), [
            PDO::ATTR_ERRMODE            => PDO::ERRMODE_EXCEPTION,
            PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
            PDO::ATTR_EMULATE_PREPARES   => false,
            PDO::ATTR_TIMEOUT            => 6,
        ]);
    } catch (PDOException $e) {
        error_log('[FindTrack] DB connection failed: ' . $e->getMessage());
        http_response_code(503);
        exit('Database connection failed. Start MySQL from the XAMPP Control Panel, then run '
            . 'C:\FindTrackAI\scripts\health_check.bat for details.');
    }
    return $pdo;
}

/** True when the schema is importable/ready (tables exist). */
function db_schema_ready(): bool
{
    try {
        $row = db()->query("SHOW TABLES LIKE 'users'")->fetch();
        return (bool)$row;
    } catch (Throwable) {
        return false;
    }
}

/**
 * Lightweight auto-upgrade for databases created before the V2 schema:
 * adds the public-directory columns, public sighting columns, the media
 * is_public flag and the two Telegram tables when they are missing. The
 * official upgrade path is database\migration_v2.sql - this helper only
 * guarantees the code does not crash on a not-yet-migrated database.
 * Safe to call on every request (cached per request; failures only logged).
 */
function db_ensure_public_columns(): void
{
    static $checked = false;
    if ($checked) {
        return;
    }
    $checked = true;
    try {
        $pdo = db();
        $hasColumn = function (string $table, string $column) use ($pdo): bool {
            $q = $pdo->query("SHOW COLUMNS FROM `{$table}` LIKE " . $pdo->quote($column));
            return (bool)$q->fetch();
        };
        $hasTable = function (string $table) use ($pdo): bool {
            $q = $pdo->query("SHOW TABLES LIKE " . $pdo->quote($table));
            return (bool)$q->fetch();
        };

        if (!$hasColumn('missing_person_cases', 'is_public_success')) {
            db()->exec(
                "ALTER TABLE missing_person_cases
                 ADD COLUMN resolved_at DATETIME NULL AFTER status,
                 ADD COLUMN is_public_success TINYINT(1) NOT NULL DEFAULT 0 AFTER resolved_at"
            );
        }
        if (!$hasColumn('missing_person_cases', 'is_public')) {
            db()->exec(
                "ALTER TABLE missing_person_cases
                 ADD COLUMN is_public TINYINT(1) NOT NULL DEFAULT 0 AFTER is_public_success,
                 ADD COLUMN public_approved_by INT UNSIGNED NULL AFTER is_public,
                 ADD COLUMN public_approved_at DATETIME NULL AFTER public_approved_by,
                 ADD COLUMN public_fields SET('AGE','GENDER') NOT NULL DEFAULT '' AFTER public_approved_at,
                 ADD COLUMN public_description TEXT NULL AFTER public_fields"
            );
        }
        if (!$hasColumn('sightings', 'reference_code')) {
            db()->exec(
                "ALTER TABLE sightings
                 MODIFY COLUMN source_type ENUM('CAMERA_CAPTURE','PHOTO_UPLOAD','VIDEO_UPLOAD','MANUAL_REPORT','PUBLIC_WEB') NOT NULL,
                 ADD COLUMN reference_code VARCHAR(24) NULL AFTER status,
                 ADD COLUMN reporter_name VARCHAR(120) NULL AFTER reference_code,
                 ADD COLUMN reporter_contact VARCHAR(160) NULL AFTER reporter_name,
                 ADD COLUMN reporter_ip VARCHAR(45) NULL AFTER reporter_contact"
            );
        }
        if (!$hasColumn('media_files', 'is_public')) {
            db()->exec("ALTER TABLE media_files ADD COLUMN is_public TINYINT(1) NOT NULL DEFAULT 0 AFTER sha256");
        }
        if (!$hasTable('telegram_settings')) {
            db()->exec(
                "CREATE TABLE telegram_settings (
                    setting_key   VARCHAR(60)  NOT NULL,
                    setting_value VARCHAR(255) NOT NULL DEFAULT '',
                    updated_by    INT UNSIGNED NULL,
                    updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    PRIMARY KEY (setting_key)
                 ) ENGINE=InnoDB"
            );
        }
        if (!$hasTable('telegram_publications')) {
            db()->exec(
                "CREATE TABLE telegram_publications (
                    id                  BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
                    case_id             INT UNSIGNED NULL,
                    announcement_type   ENUM('MISSING_ALERT','FOUND_ALERT','TEST_CHANNEL') NOT NULL,
                    caption             TEXT NOT NULL,
                    media_file_id       INT UNSIGNED NULL,
                    status              ENUM('PENDING','SENT','FAILED','SKIPPED') NOT NULL DEFAULT 'PENDING',
                    telegram_message_id VARCHAR(32)  NULL,
                    attempts            INT UNSIGNED NOT NULL DEFAULT 0,
                    last_error          TEXT         NULL,
                    created_at          DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    sent_at             DATETIME     NULL,
                    updated_at          DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    PRIMARY KEY (id),
                    UNIQUE KEY uq_pub_case_type (case_id, announcement_type)
                 ) ENGINE=InnoDB"
            );
        }
    } catch (Throwable $e) {
        error_log('[FindTrack] schema auto-upgrade skipped: ' . $e->getMessage());
    }
}
