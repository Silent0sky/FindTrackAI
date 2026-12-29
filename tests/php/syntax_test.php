<?php
/**
 * Test suite: PHP SYNTAX VALIDATION
 * Runs php -l over every PHP file of the project. A file that does not parse
 * cannot be exercised by any other test, so this suite runs first.
 *
 * Usage:  php tests\php\syntax_test.php
 */
declare(strict_types=1);

require_once __DIR__ . '/../lib/result.php';
require_once __DIR__ . '/../lib/sqlite_mirror.php';

$root = ft_project_root();
$t = new TestRecorder();

$files = iterator_to_array(new RecursiveIteratorIterator(
    new RecursiveDirectoryIterator($root, FilesystemIterator::SKIP_DOTS)
));
$phpFiles = [];
foreach ($files as $f) {
    if ($f->isFile() && str_ends_with($f->getFilename(), '.php')
        && !str_contains($f->getPathname(), DIRECTORY_SEPARATOR . 'storage' . DIRECTORY_SEPARATOR)) {
        $phpFiles[] = $f->getPathname();
    }
}
sort($phpFiles);

$failed = [];
foreach ($phpFiles as $file) {
    $out = [];
    $code = 0;
    exec(sprintf('%s -l %s 2>&1', escapeshellarg(PHP_BINARY), escapeshellarg($file)), $out, $code);
    $label = 'php -l ' . str_replace($root . DIRECTORY_SEPARATOR, '', $file);
    if ($code === 0) {
        $t->passed($label);
    } else {
        $t->failed($label, trim(implode(' ', $out)));
        $failed[] = $label;
    }
}

$t->writeJson(__DIR__ . '/../results/php_syntax.json', 'php-syntax');
echo $t->summaryLine('PHP syntax') . "\n";
exit($t->exitCode());
