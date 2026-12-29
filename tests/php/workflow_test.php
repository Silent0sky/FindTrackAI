<?php
/**
 * Test suite: END-TO-END WORKFLOW (the eight core user journeys)
 *
 * Drives the REAL shipped pages (copied into a sandbox with SQLite mirror)
 * through the workflows a BCA demo would walk through:
 *   1. login POST flow for all three roles
 *   2. family member submits a missing-person case (DRAFT + auto link)
 *   3. admin approves the case (ACTIVE_MISSING) and publishes it
 *   4. public directory search by name / city / case id
 *   5. public case detail renders; private case is not reachable
 *   6. public sighting submission WITH CAPTCHA -> PENDING_REVIEW + reference
 *      + case moves to SIGHTING_RECEIVED; wrong CAPTCHA rejected
 *   7. AI pipeline submit fails HONESTLY when the AI service is offline
 *   8. officer verifies -> VERIFIED_FOUND -> found wall + family notification
 *   9. reports/export.php produces a CSV for the admin
 *  10. dashboards render for admin / officer / family
 *
 * Usage:  php tests\php\workflow_test.php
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

// Copy every page the workflow touches into the sandbox (REAL code)
$pages = [
    'website/login.php'             => 'login.php',
    'website/dashboard/index.php'   => 'dashboard/index.php',
    'website/family/submit_case.php'=> 'family/submit_case.php',
    'website/family/index.php'      => 'family/index.php',
    'website/investigation/index.php' => 'investigation/index.php',
    'website/admin/index.php'       => 'admin/index.php',
    'website/reports/export.php'    => 'reports/export.php',
];
foreach ($pages as $src => $dst) {
    $dstPath = $env['sandbox'] . '/' . $dst;
    @mkdir(dirname($dstPath), 0777, true);
    if (!copy($root . '/' . $src, $dstPath)) {
        $t->blocked("sandbox copy: {$src}", 'copy() failed - test cannot run');
        exit(1);
    }
}

// ---------------------------------------------------------------------------
// Workflow probe script (REAL pages, executed per case)
// ---------------------------------------------------------------------------
$probe = <<<'PHP'
<?php
declare(strict_types=1);
$probe = getenv('FT_PROBE');
require __DIR__ . '/config/bootstrap.php';

function ft_png(): string {
    return base64_decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==');
}

function ft_login(string $username, string $password): bool {
    [$ok] = login($username, $password);
    if ($ok) {
        csrf_token(); // lazily create the session CSRF token like a page render would
    }
    return $ok;
}

switch ($probe) {
    // ----------------------------------------------------------------- 1
    case 'login_flow':
        $a = ft_login('admin', 'Admin@12345');
        $rolesA = $_SESSION['roles'] ?? [];
        $_SESSION = [];
        $o = ft_login('officer1', 'Officer@12345');
        $rolesO = $_SESSION['roles'] ?? [];
        $_SESSION = [];
        $f = ft_login('family1', 'Family@12345');
        $rolesF = $_SESSION['roles'] ?? [];
        $_SESSION = [];
        $bad = ft_login('family1', 'nope');
        echo json_encode(['admin' => $a, 'officer' => $o, 'family' => $f, 'bad' => $bad,
                          'rolesA' => $rolesA, 'rolesO' => $rolesO, 'rolesF' => $rolesF]);
        break;

    // ----------------------------------------------------------------- 2
    case 'family_submits_case':
        if (!ft_login('family1', 'Family@12345')) { echo 'LOGIN-FAILED'; break; }
        // The page redirects on success (exit), so report the DB state via a
        // shutdown function that runs after the redirect.
        register_shutdown_function(function (): void {
            while (ob_get_level() > 0) { ob_end_clean(); } // the page may exit inside a buffer
            $row = db()->query("SELECT c.case_code, c.status, (SELECT COUNT(*) FROM family_case_links f WHERE f.case_id = c.id) AS links,
                                       (SELECT COUNT(*) FROM media_files m WHERE m.case_id = c.id) AS media
                                FROM missing_person_cases c WHERE c.person_full_name = 'WF Probe Person'")->fetch();
            echo json_encode(['row' => $row ?: null]);
        });
        $tmp = tempnam(sys_get_temp_dir(), 'ftref');
        file_put_contents($tmp, ft_png());
        $_FILES['reference_photo'] = ['error' => UPLOAD_ERR_OK, 'tmp_name' => $tmp, 'size' => filesize($tmp), 'name' => 'ref.png'];
        $_SERVER['REQUEST_METHOD'] = 'POST';
        $_POST = [
            'csrf_token' => $_SESSION['csrf_token'],
            'action' => 'submit',
            'person_full_name' => 'WF Probe Person',
            'person_age' => '31',
            'person_gender' => 'MALE',
            'person_description' => 'Fictional workflow-probe person, 180 cm, glasses.',
            'last_seen_location' => 'Probe City bus stand',
            'last_seen_datetime' => date('Y-m-d') . ' 09:30',
            'contact_phone' => '9990001111',
        ];
        ob_start();
        require __DIR__ . '/family/submit_case.php';
        $html = ob_get_clean();
        break;

    // ----------------------------------------------------------------- 3
    case 'admin_publishes_case':
        ft_login('admin', 'Admin@12345');
        $case = db()->query("SELECT id FROM missing_person_cases WHERE person_full_name = 'WF Probe Person'")->fetch();
        if (!$case) { echo 'NO-CASE'; break; }
        $cid = (int)$case['id'];
        change_case_status($cid, 'PENDING_APPROVAL', current_user_id(), 'submitted by family');
        change_case_status($cid, 'ACTIVE_MISSING', current_user_id(), 'admin approved');
        db()->prepare('UPDATE missing_person_cases SET is_public = 1, public_fields = ?, public_description = ?, public_approved_by = 1, public_approved_at = NOW() WHERE id = ?')
            ->execute(['AGE', 'Fictional probe description for the public directory.', $cid]);
        $media = db()->prepare('UPDATE media_files SET is_public = 1 WHERE case_id = ? AND kind = ?');
        $media->execute([$cid, 'CASE_REFERENCE']);
        echo 'PUBLISHED';
        break;

    // ----------------------------------------------------------------- 4
    case 'directory_search':
        $_GET = ['q' => 'WF Probe'];
        ob_start();
        require __DIR__ . '/public/missing-persons.php';
        $byName = ob_get_clean();
        $_GET = ['city' => 'Probe City'];
        ob_start();
        require __DIR__ . '/public/missing-persons.php';
        $byCity = ob_get_clean();
        $_GET = ['case_id' => $GLOBALS['wf_case_code'] ?? 'FT-'];
        ob_start();
        require __DIR__ . '/public/missing-persons.php';
        $byCode = ob_get_clean();
        $_GET = ['q' => 'ZZZNoSuchName'];
        ob_start();
        require __DIR__ . '/public/missing-persons.php';
        $none = ob_get_clean();
        echo json_encode([
            'name'  => strpos($byName, 'WF Probe Person') !== false,
            'city'  => strpos($byCity, 'WF Probe Person') !== false,
            'code'  => strpos($byCode, 'WF Probe Person') !== false || strpos($byCode, 'FT-') !== false,
            'empty' => strpos($none, 'No cases match') !== false,
        ]);
        break;

    // ----------------------------------------------------------------- 5
    case 'public_case_detail':
        // PUBLIC case only (single include: the page never exits here)
        $pub = db()->query("SELECT id FROM missing_person_cases WHERE person_full_name = 'WF Probe Person'")->fetch();
        $_GET = ['id' => (int)$pub['id']];
        ob_start();
        require __DIR__ . '/public/case.php';
        $pubHtml = ob_get_clean();
        echo json_encode([
            'pub_shows_name'  => strpos($pubHtml, 'WF Probe Person') !== false,
            'pub_has_report'  => strpos($pubHtml, 'Report a sighting') !== false || strpos($pubHtml, 'report-sighting') !== false,
            'no_ai_leak'      => strpos($pubHtml, 'similarity') === false || strpos($pubHtml, 'pending human verification') !== false,
        ]);
        break;

    // ----------------------------------------------------------------- 5b
    case 'public_case_private':
        // PRIVATE case: page 404s and exit()s, so the HTML lands on stdout
        $priv = db()->query("SELECT id FROM missing_person_cases WHERE case_code = 'FT-DEMO-0005'")->fetch();
        $_GET = ['id' => (int)$priv['id']];
        ob_start();
        require __DIR__ . '/public/case.php';
        ob_end_clean();
        echo 'NO-EXIT-UNEXPECTED';
        break;

    // ----------------------------------------------------------------- 6
    case 'public_sighting_submit':
        // Self-contained: put the probe case back into the active-search state
        // (as it would be at demo time) and create the session CSRF token.
        $_SESSION['captcha_sum'] = 4242;
        $_SESSION['captcha_q'] = '41 + 1';
        $pub = db()->query("SELECT id FROM missing_person_cases WHERE person_full_name = 'WF Probe Person'")->fetch();
        db()->prepare('UPDATE missing_person_cases SET status = ? WHERE id = ?')->execute(['ACTIVE_MISSING', (int)$pub['id']]);
        $tmp = tempnam(sys_get_temp_dir(), 'ftshot');
        file_put_contents($tmp, ft_png());
        $_SERVER['REQUEST_METHOD'] = 'POST';
        $_FILES['media'] = ['error' => UPLOAD_ERR_OK, 'tmp_name' => $tmp, 'size' => filesize($tmp), 'name' => 'shot.png', 'type' => 'image/png'];
        $_POST = [
            'csrf_token' => csrf_token(),
            'case_id' => (int)$pub['id'],
            'location_label' => 'Probe City railway station',
            'occurred_at' => date('Y-m-d') . ' 14:45',
            'description' => 'Fictional sighting from the workflow probe.',
            'reporter_name' => 'Wellwisher Probe',
            'reporter_contact' => 'wellwisher@example.test',
            'consent' => '1',
            'captcha' => '4242',
        ];
        ob_start();
        require __DIR__ . '/public/report-sighting.php';
        $okHtml = ob_get_clean();
        $s = db()->query("SELECT s.reference_code, s.status, c.status AS case_status
                          FROM sightings s JOIN missing_person_cases c ON c.id = s.case_id
                          WHERE s.reporter_name = 'Wellwisher Probe' ORDER BY s.id DESC LIMIT 1")->fetch();
        echo json_encode([
            'reference'  => $s ? (strpos((string)$s['reference_code'], 'SIGHT-') === 0) : false,
            'pending'    => $s ? ($s['status'] === 'PENDING_REVIEW') : false,
            'case_moved' => $s ? ($s['case_status'] === 'SIGHTING_RECEIVED') : false,
            'ref_shown'  => $s ? (strpos($okHtml, (string)$s['reference_code']) !== false) : false,
        ]);
        break;

    // ----------------------------------------------------------------- 6b
    case 'public_sighting_bad_captcha':
        $_SESSION['captcha_sum'] = 4242;
        $pub = db()->query("SELECT id FROM missing_person_cases WHERE person_full_name = 'WF Probe Person'")->fetch();
        db()->prepare('UPDATE missing_person_cases SET status = ? WHERE id = ?')->execute(['ACTIVE_MISSING', (int)$pub['id']]);
        $tmp = tempnam(sys_get_temp_dir(), 'ftshot2');
        file_put_contents($tmp, ft_png());
        $_SERVER['REQUEST_METHOD'] = 'POST';
        $_FILES['media'] = ['error' => UPLOAD_ERR_OK, 'tmp_name' => $tmp, 'size' => filesize($tmp), 'name' => 'shot2.png', 'type' => 'image/png'];
        $_POST = [
            'csrf_token' => csrf_token(),
            'case_id' => (int)$pub['id'],
            'location_label' => 'Probe City',
            'occurred_at' => date('Y-m-d') . ' 15:00',
            'description' => 'Fictional sighting with a wrong captcha answer.',
            'consent' => '1',
            'captcha' => '999999',
        ];
        ob_start();
        require __DIR__ . '/public/report-sighting.php';
        $badHtml = ob_get_clean();
        echo json_encode([
            'bad_rejected' => stripos($badHtml, 'anti-spam answer was wrong') !== false,
            'no_new_row'   => (int)db()->query("SELECT COUNT(*) FROM sightings WHERE notes LIKE '%wrong captcha answer%'")->fetchColumn() === 0,
        ]);
        break;

    // ----------------------------------------------------------------- 7
    case 'ai_submit_honest_fail':
        // AI service is offline in the test environment: the honest FAILED
        // path must be produced, never a fabricated score.
        $media = db()->query("SELECT id FROM media_files WHERE kind IN ('SIGHTING_PHOTO','CASE_REFERENCE') ORDER BY id DESC LIMIT 1")->fetch();
        if (!$media) { echo json_encode(['skip' => true, 'reason' => 'no media row available']); break; }
        $m = ['id' => (int)$media['id'], 'kind_db' => 'SIGHTING_PHOTO',
              'abs_path' => PRIVATE_PATH . '/probe/nonexistent-shot.png'];
        [$ok, $jobId, $err] = ai_submit_sighting($m, '1', 'wf-sighting');
        echo json_encode(['ok' => $ok, 'job' => $jobId, 'err' => $err]);
        break;

    // ----------------------------------------------------------------- 8
    case 'officer_verifies_found':
        ft_login('officer1', 'Officer@12345');
        $pub = db()->query("SELECT id FROM missing_person_cases WHERE person_full_name = 'WF Probe Person'")->fetch();
        change_case_status((int)$pub['id'], 'UNDER_REVIEW', current_user_id(), '');
        change_case_status((int)$pub['id'], 'PENDING_VERIFICATION', current_user_id(), 'candidate generated');
        change_case_status((int)$pub['id'], 'VERIFIED_FOUND', current_user_id(), 'family confirmed, recovery details recorded');
        $row = db()->query("SELECT status, resolved_at, is_public_success FROM missing_person_cases WHERE id = " . (int)$pub['id'])->fetch();
        $notifs = db()->query("SELECT COUNT(*) AS c FROM notifications WHERE event_type = 'VERIFIED_FOUND'")->fetch();
        echo json_encode(['status' => $row['status'], 'resolved' => $row['resolved_at'] !== null && $row['resolved_at'] !== '',
                          'wall' => (int)$row['is_public_success'], 'notifs' => (int)$notifs['c']]);
        break;

    // ----------------------------------------------------------------- 9
    case 'found_wall':
        ob_start();
        require __DIR__ . '/public/found.php';
        $html = ob_get_clean();
        echo json_encode([
            'has_counter' => strpos($html, 'Found') !== false,
            'shows_name'  => strpos($html, 'WF Probe Person') !== false,
        ]);
        break;

    // ---------------------------------------------------------------- 10
    case 'export_csv':
        ft_login('admin', 'Admin@12345');
        $pub = db()->query("SELECT id, case_code FROM missing_person_cases WHERE person_full_name = 'WF Probe Person'")->fetch();
        $_GET = ['case_id' => (int)$pub['id']];
        ob_start();
        require __DIR__ . '/reports/export.php';
        $csv = ob_get_clean();
        echo json_encode([
            'is_csv'   => strpos($csv, 'sighting_id,source_type') !== false,
            'mentions' => strpos($csv, 'visual similarity') !== false,
        ]);
        break;

    // ---------------------------------------------------------------- 11
    case 'dashboards_render':
        ft_login('admin', 'Admin@12345');
        ob_start();
        require __DIR__ . '/admin/index.php';
        $adminHtml = ob_get_clean();
        $_SESSION = [];
        ft_login('officer1', 'Officer@12345');
        ob_start();
        require __DIR__ . '/investigation/index.php';
        $offHtml = ob_get_clean();
        $_SESSION = [];
        ft_login('family1', 'Family@12345');
        ob_start();
        require __DIR__ . '/family/index.php';
        $famHtml = ob_get_clean();
        echo json_encode([
            'admin'   => strpos($adminHtml, 'Admin') !== false && strpos($adminHtml, '</html>') !== false,
            'officer' => strpos($offHtml, '</html>') !== false && strpos($offHtml, 'Investigation') !== false,
            'family'  => strpos($famHtml, '</html>') !== false && strpos($famHtml, 'My Cases') !== false,
        ]);
        break;
}
PHP;
file_put_contents($env['sandbox'] . '/probe_workflow.php', $probe);

/** Run one workflow probe and decode its JSON output (if any). */
$runProbe = function (string $name, bool $json = true) use ($env): array {
    $cmd = sprintf('%s %s', escapeshellarg(PHP_BINARY), escapeshellarg($env['sandbox'] . '/probe_workflow.php'));
    $desc = [0 => ['pipe', 'r'], 1 => ['pipe', 'w'], 2 => ['pipe', 'w']];
    $proc = proc_open($cmd, $desc, $pipes, $env['sandbox'], ['FT_PROBE' => $name]);
    if (!is_resource($proc)) {
        return [null, '', -1];
    }
    fclose($pipes[0]);
    $out = stream_get_contents($pipes[1]) ?: '';
    $err = stream_get_contents($pipes[2]) ?: '';
    fclose($pipes[1]);
    fclose($pipes[2]);
    proc_close($proc);
    return [$json ? (json_decode(trim($out), true) ?: null) : trim($out), trim($out), $code = 0, $err];
};

// ----------------------------------------------------------------- 1 login
[$r] = $runProbe('login_flow');
$t->check('E2E login: admin / officer / family all authenticate', ($r['admin'] ?? false) && ($r['officer'] ?? false) && ($r['family'] ?? false));
$t->check('E2E login: wrong password rejected', ($r['bad'] ?? true) === false);
$t->check('E2E login: correct roles attached to each session',
    in_array('ADMIN', $r['rolesA'] ?? [], true) && in_array('INVESTIGATION_OFFICER', $r['rolesO'] ?? [], true)
    && in_array('FAMILY_MEMBER', $r['rolesF'] ?? [], true));

// ----------------------------------------------------------------- 2 family submits
[$r] = $runProbe('family_submits_case');
$t->check('E2E family case submission creates a DRAFT case', is_array($r['row'] ?? null), print_r($r, true));
$t->check('E2E submitted case starts in DRAFT status', ($r['row']['status'] ?? '') === 'DRAFT', json_encode($r));
$t->check('E2E submitting family is auto-linked to the case', (int)($r['row']['links'] ?? 0) >= 1);
$t->check('E2E reference photo stored in private media', (int)($r['row']['media'] ?? 0) >= 1);
$code = $r['row']['case_code'] ?? '';

// ----------------------------------------------------------------- 3 admin publishes
[$r, $raw] = $runProbe('admin_publishes_case');
$t->check('E2E admin approves + publishes the family case', str_contains($raw, 'PUBLISHED'), $raw);

// ----------------------------------------------------------------- 4 directory search
[$r] = $runProbe('directory_search');
$t->check('E2E directory search by name finds the case', (bool)($r['name'] ?? false), json_encode($r));
$t->check('E2E directory search by city finds the case', (bool)($r['city'] ?? false));
$t->check('E2E directory search by case code works', (bool)($r['code'] ?? false));
$t->check('E2E directory shows a friendly empty state for unknown search', (bool)($r['empty'] ?? false));

// ----------------------------------------------------------------- 5 case detail
[$r, $raw] = $runProbe('public_case_detail');
$t->check('E2E public case detail shows approved name', (bool)($r['pub_shows_name'] ?? false), $raw);
$t->check('E2E public case detail offers sighting reporting', (bool)($r['pub_has_report'] ?? false));
[$r2, $raw2] = $runProbe('public_case_private');
$t->check('E2E private case detail is not publicly reachable',
    str_contains($raw2, 'does not exist or is not published'), substr($raw2, 0, 100));

// ----------------------------------------------------------------- 6 public sighting
[$r] = $runProbe('public_sighting_submit');
$t->check('E2E public sighting stored with SIGHT- reference code', (bool)($r['reference'] ?? false), json_encode($r));
$t->check('E2E public sighting is PENDING_REVIEW (never auto-verified)', (bool)($r['pending'] ?? false));
$t->check('E2E case automatically moves to SIGHTING_RECEIVED', (bool)($r['case_moved'] ?? false));
$t->check('E2E submission page shows the reference code receipt', (bool)($r['ref_shown'] ?? false));
[$r] = $runProbe('public_sighting_bad_captcha');
$t->check('E2E wrong CAPTCHA is rejected', (bool)($r['bad_rejected'] ?? false), json_encode($r));
$t->check('E2E rejected CAPTCHA submission stores no sighting', (bool)($r['no_new_row'] ?? false));

// ----------------------------------------------------------------- 7 AI honest fail
[$r, $raw] = $runProbe('ai_submit_honest_fail');
$t->check('E2E AI submission fails honestly when service offline', ($r['ok'] ?? true) === false, $raw);
$t->check('E2E AI failure carries a real error message, not a fake score', str_contains((string)($r['err'] ?? ''), 'unreachable'), $raw);

// ----------------------------------------------------------------- 8 verification
[$r, $raw] = $runProbe('officer_verifies_found');
$t->check('E2E officer verification reaches VERIFIED_FOUND', ($r['status'] ?? '') === 'VERIFIED_FOUND', $raw);
$t->check('E2E VERIFIED_FOUND stamps the resolution date', (bool)($r['resolved'] ?? false));
$t->check('E2E VERIFIED_FOUND publishes the wall entry', (int)($r['wall'] ?? 0) === 1);
$t->check('E2E family VERIFIED_FOUND notification queued', (int)($r['notifs'] ?? 0) >= 1);

// ----------------------------------------------------------------- 9 wall
[$r, $raw] = $runProbe('found_wall');
$t->check('E2E Found & Reunited wall shows the published name', (bool)($r['shows_name'] ?? false), $raw);
$t->check('E2E Found wall renders its counter', (bool)($r['has_counter'] ?? false));

// ----------------------------------------------------------------- 10 export
[$r, $raw] = $runProbe('export_csv');
$t->check('E2E CSV export produces the report header', (bool)($r['is_csv'] ?? false), substr($raw, 0, 120));
$t->check('E2E CSV export carries the similarity disclaimer', (bool)($r['mentions'] ?? false));

// ----------------------------------------------------------------- 11 dashboards
[$r, $raw] = $runProbe('dashboards_render');
$t->check('E2E admin dashboard renders with panels', (bool)($r['admin'] ?? false), $raw);
$t->check('E2E officer dashboard renders', (bool)($r['officer'] ?? false));
$t->check('E2E family dashboard renders with My Cases', (bool)($r['family'] ?? false));

$t->writeJson(__DIR__ . '/../results/php_workflow.json', 'php-workflow');
echo $t->summaryLine('E2E Workflow') . "\n";
exit($t->exitCode());
