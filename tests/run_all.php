<?php
/**
 * FindTrack AI - master test runner.
 *
 * Executes every test suite (PHP + Python + integration) and aggregates the
 * per-suite JSON results into tests/results/last_run.json + last_run.txt.
 *
 * Exit code: 0 when no suite reported FAILED (BLOCKED / NOT TESTED are
 * allowed and preserved verbatim - they are honest "cannot verify here"
 * outcomes, e.g. missing model weights or an offline AI service).
 *
 * Usage:
 *     php tests\run_all.php                (from the project root)
 *     php tests/run_all.php
 */
declare(strict_types=1);

require_once __DIR__ . '/lib/sqlite_mirror.php';

$root = ft_project_root();
$resultsDir = $root . '/tests/results';
if (!is_dir($resultsDir)) {
    mkdir($resultsDir, 0777, true);
}

echo "==============================================================\n";
echo " FindTrack AI - test suite run\n";
echo " Started: " . date('Y-m-d H:i:s') . "\n";
echo " PHP: " . PHP_VERSION . ' | SAPI: ' . PHP_SAPI . "\n";
echo "==============================================================\n\n";

/** @var array<int, array{name:string,cmd:string,exit:int,summary:string,json:string}> $suites */
$suites = [];

$phpSuites = [
    'PHP syntax validation'      => __DIR__ . '/php/syntax_test.php',
    'Authentication & RBAC'      => __DIR__ . '/php/auth_test.php',
    'Security controls'          => __DIR__ . '/php/security_test.php',
    'Database integration'       => __DIR__ . '/php/database_test.php',
    'End-to-end workflow'        => __DIR__ . '/php/workflow_test.php',
];

foreach ($phpSuites as $name => $script) {
    echo "--------------------------------------------------------------\n";
    echo "SUITE: {$name}\n";
    $cmd = sprintf('%s %s 2>&1', escapeshellarg(PHP_BINARY), escapeshellarg($script));
    $output = [];
    $code = 0;
    exec($cmd, $output, $code);
    echo implode("\n", $output) . "\n";
    $jsonFile = dirname($script) . '/../results/' . basename(dirname($script)) . '_' .
        str_replace('_test.php', '.json', basename($script));
    $summary = '';
    foreach ($output as $line) {
        if (str_contains($line, ' passed,')) {
            $summary = trim($line);
        }
    }
    $suites[] = ['name' => $name, 'cmd' => $script, 'exit' => $code,
                 'summary' => $summary, 'json' => is_file($jsonFile) ? $jsonFile : ''];
}

$pythonSuites = [
    'Python syntax validation' => __DIR__ . '/python/syntax_test.py',
    'Python module imports'    => __DIR__ . '/python/import_test.py',
    'Device detection'         => __DIR__ . '/python/device_test.py',
    'Image processing'         => __DIR__ . '/python/image_processing_test.py',
    'Similarity matching'      => __DIR__ . '/python/similarity_test.py',
    'Model loading'            => __DIR__ . '/python/model_loading_test.py',
    'AI API integration'       => __DIR__ . '/integration/ai_api_test.py',
    'Telegram workflow'        => __DIR__ . '/integration/telegram_test.py',
];

$pythonBin = getenv('FT_PYTHON') ?: (strtoupper(substr(PHP_OS, 0, 3)) === 'WIN' ? 'python' : 'python3');
foreach ($pythonSuites as $name => $script) {
    echo "--------------------------------------------------------------\n";
    echo "SUITE: {$name}\n";
    $cmd = sprintf('%s %s 2>&1', escapeshellarg($pythonBin), escapeshellarg($script));
    $output = [];
    $code = 0;
    exec($cmd, $output, $code);
    echo implode("\n", $output) . "\n";
    $summary = '';
    foreach ($output as $line) {
        if (str_contains($line, ' passed,')) {
            $summary = trim($line);
        }
    }
    $suites[] = ['name' => $name, 'cmd' => $script, 'exit' => $code, 'summary' => $summary, 'json' => ''];
}

// ---------------------------------------------------------------------------
// Aggregate: read every suite JSON the suites actually wrote
// ---------------------------------------------------------------------------
$total = ['PASSED' => 0, 'FAILED' => 0, 'BLOCKED' => 0, 'NOT TESTED' => 0];
$summarised = 0;
foreach (glob($resultsDir . '/*.json') ?: [] as $jsonPath) {
    if (str_contains($jsonPath, 'last_run')) {
        continue;
    }
    $data = json_decode((string)file_get_contents($jsonPath), true);
    if (isset($data['summary'])) {
        foreach ($data['summary'] as $k => $v) {
            $total[$k] = ($total[$k] ?? 0) + $v;
        }
        $summarised++;
    }
}
$anyFailed = array_reduce($suites, fn ($c, $s) => $c || $s['exit'] !== 0, false);

$report = [
    'ran_at'   => date('c'),
    'php'      => PHP_VERSION,
    'suites'   => $suites,
    'totals'   => $total,
    'verdict'  => $anyFailed ? 'FAILED' : 'PASSED (with blocked items where the environment cannot verify)',
];
file_put_contents($resultsDir . '/last_run.json', json_encode($report, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES));

$text = "FindTrack AI test run - " . date('Y-m-d H:i:s') . "\n"
    . str_repeat('=', 60) . "\n";
foreach ($suites as $s) {
    $status = $s['exit'] === 0 ? 'OK' : 'FAILED';
    $text .= sprintf("[%s] %-28s %s\n", $status, $s['name'], $s['summary']);
}
$text .= str_repeat('=', 60) . "\n"
    . "TOTAL: {$total['PASSED']} passed, {$total['FAILED']} failed, {$total['BLOCKED']} blocked, {$total['NOT TESTED']} not tested\n"
    . "Verdict: " . $report['verdict'] . "\n";
file_put_contents($resultsDir . '/last_run.txt', $text);

echo "==============================================================\n";
echo "TOTAL: {$total['PASSED']} passed, {$total['FAILED']} failed, "
    . "{$total['BLOCKED']} blocked, {$total['NOT TESTED']} not tested\n";
echo "Results written to tests/results/last_run.json and last_run.txt\n";
echo "Verdict: " . $report['verdict'] . "\n";
exit($anyFailed ? 1 : 0);
