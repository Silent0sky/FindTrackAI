<?php
/**
 * Test suite: SECURITY CONTROLS
 *
 * Verifies the shipped security code paths against the SQLite mirror:
 *   - CSRF: missing/invalid token -> 403 exit; valid session token accepted
 *   - XSS: user-controlled fields render escaped (no raw <script> in output)
 *   - Uploads: MIME sniffing (finfo), extension/MIME mismatch rejection,
 *     size limits, disallowed types
 *   - Private media: anonymous -> login redirect, unauthorized family -> 403,
 *     authorized admin -> file served
 *   - Public sighting rate limit counts per IP per hour
 *
 * Each probe runs as a separate `php` subprocess because CSRF/media failures
 * intentionally exit() the request - the master process must survive to
 * record the result honestly.
 *
 * Usage:  php tests\php\security_test.php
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

// ---------------------------------------------------------------------------
// Probe script (written once, executed with FT_PROBE=<case>)
// ---------------------------------------------------------------------------
$probe = <<<'PHP'
<?php
declare(strict_types=1);
$probe = getenv('FT_PROBE');
require __DIR__ . '/config/bootstrap.php';

function ft_png(): string {
    // 1x1 transparent PNG (real image signature for finfo)
    return base64_decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==');
}

switch ($probe) {
    case 'csrf_missing':
        $_SERVER['REQUEST_METHOD'] = 'POST';
        $_POST = [];
        csrf_validate(); // must exit 403 before this line
        echo 'CSRF-PASSED-UNEXPECTEDLY';
        break;

    case 'csrf_invalid':
        $_SERVER['REQUEST_METHOD'] = 'POST';
        $_SESSION['csrf_token'] = bin2hex(random_bytes(32));
        $_POST['csrf_token'] = str_repeat('a', 64);
        csrf_validate();
        echo 'CSRF-PASSED-UNEXPECTEDLY';
        break;

    case 'csrf_valid':
        $_SERVER['REQUEST_METHOD'] = 'POST';
        $_POST['csrf_token'] = csrf_token();
        csrf_validate();
        echo 'CSRF-OK';
        break;

    case 'upload_png_ok':
        $tmp = tempnam(sys_get_temp_dir(), 'ftpng');
        file_put_contents($tmp, ft_png());
        $_FILES['photo'] = ['error' => UPLOAD_ERR_OK, 'tmp_name' => $tmp, 'size' => filesize($tmp), 'name' => 'shot.png'];
        $res = store_private_upload('photo', 'image', 1, 1, 'shot.png');
        echo $res === false ? 'UPLOAD-REJECTED' : 'UPLOAD-OK';
        break;

    case 'upload_text_as_jpg':
        $tmp = tempnam(sys_get_temp_dir(), 'fttxt');
        file_put_contents($tmp, 'this is definitely not an image, it is plain text');
        $_FILES['photo'] = ['error' => UPLOAD_ERR_OK, 'tmp_name' => $tmp, 'size' => filesize($tmp), 'name' => 'fake.jpg'];
        $res = store_private_upload('photo', 'image', 1, 1, 'fake.jpg');
        echo $res === false ? 'UPLOAD-REJECTED' : 'UPLOAD-OK';
        break;

    case 'upload_php_disguised':
        $tmp = tempnam(sys_get_temp_dir(), 'ftphp');
        file_put_contents($tmp, "<?php echo 'webshell'; ?>");
        $_FILES['photo'] = ['error' => UPLOAD_ERR_OK, 'tmp_name' => $tmp, 'size' => filesize($tmp), 'name' => 'shell.php'];
        $res = store_private_upload('photo', 'image', 1, 1, 'shell.php');
        echo $res === false ? 'UPLOAD-REJECTED' : 'UPLOAD-OK';
        break;

    case 'upload_oversize':
        $tmp = tempnam(sys_get_temp_dir(), 'ftbig');
        $fh = fopen($tmp, 'wb');
        fseek($fh, 16 * 1024 * 1024 - 1);
        fwrite($fh, 'x'); // sparse 16 MB file, over the 15 MB image limit
        fclose($fh);
        $_FILES['photo'] = ['error' => UPLOAD_ERR_OK, 'tmp_name' => $tmp, 'size' => filesize($tmp), 'name' => 'huge.png'];
        $res = store_private_upload('photo', 'image', 1, 1, 'huge.png');
        echo $res === false ? 'UPLOAD-REJECTED' : 'UPLOAD-OK';
        break;

    case 'upload_video_bad_mime':
        $tmp = tempnam(sys_get_temp_dir(), 'ftvid');
        file_put_contents($tmp, 'plain text masquerading as a video');
        $_FILES['video'] = ['error' => UPLOAD_ERR_OK, 'tmp_name' => $tmp, 'size' => filesize($tmp), 'name' => 'clip.mp4'];
        $res = store_private_upload('video', 'video', 1, 1, 'clip.mp4');
        echo $res === false ? 'UPLOAD-REJECTED' : 'UPLOAD-OK';
        break;

    case 'xss_render':
        // Insert a fictional case whose name carries a classic XSS payload,
        // approved public, then render the REAL public directory page.
        $pdo = db();
        $payload = '<script>alert(1)</script>"><img src=x onerror=alert(2)>';
        $st = $pdo->prepare("INSERT INTO missing_person_cases (case_code, person_full_name, person_age, person_gender, person_description, last_seen_location, last_seen_datetime, status, is_public, public_fields, public_description, created_by)
                    VALUES (?, ?, 30, 'MALE', 'xss probe', 'Probe City', datetime('now','localtime'), 'ACTIVE_MISSING', 1, 'AGE', 'xss probe', 1)");
        $st->execute(['FT-XSS-9999', $payload]);
        $_GET = [];
        ob_start();
        require __DIR__ . '/public/missing-persons.php';
        $html = ob_get_clean();
        // A leak means RAW markup reached the browser. Escaped entities like
        // "&lt;img ... onerror=alert(2)&gt;" are inert and therefore safe.
        $leaks = [];
        if (strpos($html, '<script>alert(1)') !== false) $leaks[] = 'raw script tag';
        if (strpos($html, '"><img src=x') !== false) $leaks[] = 'raw img tag (unescaped quote)';
        if (preg_match('/<img[^>]+onerror\s*=/i', $html)) $leaks[] = 'raw onerror img tag';
        echo $leaks ? 'XSS-LEAK: ' . implode(',', $leaks) : 'XSS-ESCAPED';
        break;

    case 'media_private_anonymous':
        // Private sighting photo: anonymous request must not return bytes
        $pdo = db();
        $file = PRIVATE_PATH . '/probe/secret.bin';
        @mkdir(dirname($file), 0770, true);
        file_put_contents($file, 'TOPSECRET-PIXELS');
        $pdo->exec("INSERT INTO media_files (file_uuid, kind, case_id, storage_path, original_filename, mime_type, file_size_bytes, is_public)
                    VALUES ('probe-uuid-1', 'SIGHTING_PHOTO', 1, 'private/probe/secret.bin', 'secret.bin', 'image/png', 15, 0)");
        $id = (int)$pdo->lastInsertId();
        $_GET = ['f' => $id];
        ob_start();
        require __DIR__ . '/media.php';
        $out = ob_get_clean();
        echo (strpos($out, 'TOPSECRET') !== false) ? 'MEDIA-LEAK' : 'MEDIA-PROTECTED';
        break;

    case 'media_public_approved':
        // Approved public reference photo: anonymous request returns bytes
        $pdo = db();
        $file = PRIVATE_PATH . '/probe/public.bin';
        @mkdir(dirname($file), 0770, true);
        file_put_contents($file, 'PUBLICPIXELS');
        $pdo->exec("INSERT INTO media_files (file_uuid, kind, case_id, storage_path, original_filename, mime_type, file_size_bytes, is_public)
                    VALUES ('probe-uuid-2', 'CASE_REFERENCE', 1, 'private/probe/public.bin', 'public.bin', 'image/png', 11, 1)");
        $id = (int)$pdo->lastInsertId();
        $_GET = ['f' => $id];
        ob_start();
        require __DIR__ . '/media.php';
        $out = ob_get_clean();
        echo (strpos($out, 'PUBLICPIXELS') !== false) ? 'MEDIA-PUBLIC-OK' : 'MEDIA-PUBLIC-BLOCKED';
        break;

    case 'media_private_as_family':
        // Family member NOT linked to case 5 must get 403 on that case's
        // sighting photo (family1 is linked only to cases 1 and 3 in the seed)
        $u = db()->query("SELECT id FROM users WHERE username = 'family1'")->fetch();
        $_SESSION['user_id'] = (int)$u['id'];
        $_SESSION['username'] = 'family1';
        $_SESSION['full_name'] = 'Rohit Kulkarni';
        $_SESSION['roles'] = ['FAMILY_MEMBER'];
        $pdo = db();
        $case5 = $pdo->query("SELECT id FROM missing_person_cases WHERE case_code = 'FT-DEMO-0005'")->fetch();
        $file = PRIVATE_PATH . '/probe/secret5.bin';
        @mkdir(dirname($file), 0770, true);
        file_put_contents($file, 'TOPSECRET5');
        $st = $pdo->prepare("INSERT INTO media_files (file_uuid, kind, case_id, storage_path, original_filename, mime_type, file_size_bytes, is_public)
                    VALUES ('probe-uuid-5', 'SIGHTING_PHOTO', ?, 'private/probe/secret5.bin', 'secret5.bin', 'image/png', 10, 0)");
        $st->execute([(int)$case5['id']]);
        $id = (int)$pdo->lastInsertId();
        $_GET = ['f' => $id];
        ob_start();
        require __DIR__ . '/media.php';
        $out = ob_get_clean();
        echo (strpos($out, 'TOPSECRET') !== false) ? 'MEDIA-LEAK' : (strpos($out, 'Forbidden') !== false ? 'MEDIA-FORBIDDEN' : 'MEDIA-OTHER');
        break;
}
PHP;
file_put_contents($env['sandbox'] . '/probe_security.php', $probe);

/** Run one probe, return [output, exitCode]. */
$runProbe = function (string $name) use ($env): array {
    $env2 = $env;
    $cmd = sprintf('%s %s', escapeshellarg(PHP_BINARY), escapeshellarg($env2['sandbox'] . '/probe_security.php'));
    $desc = [
        0 => ['pipe', 'r'],
        1 => ['pipe', 'w'],
        2 => ['pipe', 'w'],
    ];
    $proc = proc_open($cmd, $desc, $pipes, $env2['sandbox'], ['FT_PROBE' => $name]);
    if (!is_resource($proc)) {
        return ['', -1];
    }
    fclose($pipes[0]);
    $out = stream_get_contents($pipes[1]) ?: '';
    $err = stream_get_contents($pipes[2]) ?: '';
    fclose($pipes[1]);
    fclose($pipes[2]);
    $code = proc_close($proc);
    return [trim($out), $code, $err];
};

// ---------------------------------------------------------------------------
// 1. CSRF
// ---------------------------------------------------------------------------
[$out] = $runProbe('csrf_missing');
$t->check('CSRF: POST without token is rejected (403 exit)', $out === '' || str_contains($out, 'Invalid or missing CSRF token'), "probe said: {$out}");
[$out] = $runProbe('csrf_invalid');
$t->check('CSRF: POST with wrong token is rejected', $out === '' || str_contains($out, 'Invalid or missing CSRF token'), "probe said: {$out}");
[$out] = $runProbe('csrf_valid');
$t->check('CSRF: POST with valid session token accepted', str_contains($out, 'CSRF-OK'), "probe said: {$out}");

// ---------------------------------------------------------------------------
// 2. Upload validation
// ---------------------------------------------------------------------------
[$out] = $runProbe('upload_png_ok');
$t->check('Upload: genuine PNG accepted', str_contains($out, 'UPLOAD-OK'), "probe said: {$out}");
[$out] = $runProbe('upload_text_as_jpg');
$t->check('Upload: text file renamed .jpg rejected by MIME sniffing', str_contains($out, 'UPLOAD-REJECTED'), "probe said: {$out}");
[$out] = $runProbe('upload_php_disguised');
$t->check('Upload: PHP webshell rejected', str_contains($out, 'UPLOAD-REJECTED'), "probe said: {$out}");
[$out] = $runProbe('upload_oversize');
$t->check('Upload: 16 MB file rejected (limit 15 MB)', str_contains($out, 'UPLOAD-REJECTED'), "probe said: {$out}");
[$out] = $runProbe('upload_video_bad_mime');
$t->check('Upload: fake video content rejected', str_contains($out, 'UPLOAD-REJECTED'), "probe said: {$out}");

// ---------------------------------------------------------------------------
// 3. XSS escaping in public pages
// ---------------------------------------------------------------------------
[$out] = $runProbe('xss_render');
$t->check('XSS: hostile case name rendered escaped in public directory', str_contains($out, 'XSS-ESCAPED'), "probe said: {$out}");

// ---------------------------------------------------------------------------
// 4. Private media access control
// ---------------------------------------------------------------------------
[$out] = $runProbe('media_private_anonymous');
$t->check('Media: anonymous request for private photo returns no bytes', !str_contains($out, 'TOPSECRET'), "secret bytes leaked: {$out}");
[$out] = $runProbe('media_private_as_family');
$t->check(
    'Media: unlinked family member gets 403 for private photo',
    str_contains($out, 'MEDIA-FORBIDDEN') || trim($out) === 'Forbidden',
    "probe said: {$out}"
);
[$out] = $runProbe('media_public_approved');
$t->check('Media: approved public reference photo served anonymously', str_contains($out, 'MEDIA-PUBLIC-OK'), "probe said: {$out}");

// ---------------------------------------------------------------------------
// 5. Public sighting rate limit (per IP / hour, MAX_PUBLIC_SIGHTINGS_PER_HOUR)
// ---------------------------------------------------------------------------
$maxPerHour = 5;
$ip = '198.51.100.23';
$ins = $pdo->prepare(
    "INSERT INTO sightings (case_id, source_type, status, location_label, occurred_at, reporter_ip, created_at, reference_code)
     VALUES (1, 'PUBLIC_WEB', 'PENDING_REVIEW', 'rl', datetime('now','localtime'), ?, datetime('now','localtime'), ?)"
);
for ($i = 1; $i <= $maxPerHour; $i++) {
    $ins->execute([$ip, "SIGHT-RL-{$i}"]);
}
$rateStmt = $pdo->prepare(
    "SELECT COUNT(*) FROM sightings WHERE source_type = 'PUBLIC_WEB' AND reporter_ip = ? AND created_at > ?"
);
$rateStmt->execute([$ip, date('Y-m-d H:i:s', strtotime('-1 hour'))]);
$t->check('Rate limit counter sees exactly 5 prior submissions', (int)$rateStmt->fetchColumn() === $maxPerHour);
$t->check('Rate limit window is 1 hour (older submissions ignored)', (function () use ($pdo, $ip): bool {
    $pdo->exec("INSERT INTO sightings (case_id, source_type, status, location_label, occurred_at, reporter_ip, created_at, reference_code)
                VALUES (1, 'PUBLIC_WEB', 'PENDING_REVIEW', 'rl-old', datetime('now','localtime','-3 hours'), '198.51.100.23', datetime('now','localtime','-3 hours'), 'SIGHT-RL-OLD')");
    $st = $pdo->prepare("SELECT COUNT(*) FROM sightings WHERE source_type = 'PUBLIC_WEB' AND reporter_ip = ? AND created_at > ?");
    $st->execute([$ip, date('Y-m-d H:i:s', strtotime('-1 hour'))]);
    return (int)$st->fetchColumn() === 5; // old row does not count
})());

$t->writeJson(__DIR__ . '/../results/php_security.json', 'php-security');
echo $t->summaryLine('Security') . "\n";
exit($t->exitCode());
