<?php
/**
 * FindTrack AI - test database helpers.
 *
 * Runtime tests need a database. The project targets MySQL/MariaDB (XAMPP on
 * Windows). Inside CI sandboxes there is no MySQL server, so the schema and
 * the fictional demo seed are transpiled into a SQLite file with equivalent
 * semantics (ENUM->TEXT, UNSIGNED ints->INTEGER, NOW()->datetime, MySQL
 * upserts rewritten by the FtTestPdo wrapper in the sandbox database double).
 * The mirror is built from the REAL database/findtrack.sql and
 * database/seed_demo.sql of the project, so the tests exercise the actual
 * shipped schema, not a copy that can rot.
 *
 * On a machine where MySQL IS reachable, set FT_TEST_DSN (e.g.
 * "mysql:host=127.0.0.1;dbname=findtrack_test" plus FT_TEST_USER /
 * FT_TEST_PASS) - documented for Windows users in tests/README.md.
 */
declare(strict_types=1);

/** Convert the MySQL dump into SQLite-compatible statements. */
function ft_transpile_sql(string $sql): array
{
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

    $statements = [];
    $cur = '';
    $in = null;
    foreach (str_split($sql) as $ch) {
        if ($in !== null) {
            $cur .= $ch;
            if ($ch === $in) {
                $in = null;
            }
            continue;
        }
        if ($ch === "'" || $ch === '"') {
            $in = $ch;
            $cur .= $ch;
        } elseif ($ch === ';') {
            $statements[] = trim($cur);
            $cur = '';
        } else {
            $cur .= $ch;
        }
    }
    if (trim($cur) !== '') {
        $statements[] = trim($cur);
    }

    // mirror rewrites: MySQL UPDATE..JOIN -> correlated subquery (demo seed)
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

/** Absolute path of the project root (tests/ -> project root). */
function ft_project_root(): string
{
    return dirname(__DIR__, 2);
}

/** CLI php binary used to run the other test scripts. */
function ft_php_binary(): string
{
    return PHP_BINARY;
}
