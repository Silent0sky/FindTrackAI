<?php
/**
 * FindTrack AI - AJAX: ingest browser capture (photo/short video), create the
 * sighting and submit it to the AI pipeline.
 * Auth: session + CSRF header. The capture session must belong to this user.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN, ROLE_INVESTIGATION);

header('Content-Type: application/json');

$caseId = (int)($_POST['case_id'] ?? 0);
$sessionId = $_POST['session_id'] ?? '';
$kind = ($_POST['kind'] ?? 'photo') === 'video' ? 'video' : 'photo';

if ($caseId <= 0 || !can_access_case($caseId)) {
    http_response_code(403);
    echo json_encode(['ok' => false, 'error' => 'No access to this case']);
    exit;
}

$sessionStmt = db()->prepare('SELECT * FROM camera_sessions WHERE id = ? AND user_id = ? LIMIT 1');
$sessionStmt->execute([$sessionId, current_user_id()]);
$session = $sessionStmt->fetch();
if (!$session) {
    http_response_code(403);
    echo json_encode(['ok' => false, 'error' => 'Unknown capture session (session not started by this user)']);
    exit;
}

// Store media privately (validates mime + size)
$media = store_private_upload('file', $kind, $caseId, current_user_id(), 'capture_' . date('Ymd_His'));
if (!$media) {
    $msg = '';
    foreach ($_SESSION['flash'] ?? [] as $f) {
        $msg = $f['message'];
    }
    unset($_SESSION['flash']);
    echo json_encode(['ok' => false, 'error' => $msg ?: 'Upload validation failed']);
    exit;
}

// Log the capture action
$action = $kind === 'video' ? 'RECORD_VIDEO' : 'CAPTURE_PHOTO';
db()->prepare('INSERT INTO camera_access_logs (camera_id, session_id, user_id, action, details_json) VALUES (?, ?, ?, ?, ?)')
    ->execute([$session['camera_id'], $sessionId, current_user_id(), $action,
               json_encode(['media' => $media['uuid'], 'bytes' => $media ? filesize($media['abs_path']) : 0])]);

// Create the sighting
$loc = trim($_POST['location_label'] ?? '');
$lat = ($_POST['lat'] ?? '') !== '' ? (float)$_POST['lat'] : null;
$lng = ($_POST['lng'] ?? '') !== '' ? (float)$_POST['lng'] : null;
$notes = trim($_POST['notes'] ?? '');
$stmt = db()->prepare(
    'INSERT INTO sightings (case_id, reported_by, source_type, camera_id, camera_session_id, location_label, lat, lng, occurred_at, notes, status, media_file_id)
     VALUES (?, ?, "CAMERA_CAPTURE", ?, ?, ?, ?, ?, NOW(), ?, "PENDING_REVIEW", ?)'
);
$stmt->execute([$caseId, current_user_id(), $session['camera_id'], $sessionId, $loc ?: null, $lat, $lng, $notes ?: null, $media['id']]);
$sightingId = (int)db()->lastInsertId();
db()->prepare('INSERT INTO consent_records (user_id, consent_type, case_id, reference_text, ip_address) VALUES (?, ?, ?, ?, ?)')
    ->execute([current_user_id(), 'SIGHTING_SUBMISSION', $caseId, 'Camera capture sighting #' . $sightingId, client_ip()]);
audit_log(current_user_id(), 'SIGHTING_CREATE', 'sighting', (string)$sightingId, ['case' => $caseId, 'via' => 'camera']);

// Submit to AI pipeline
[$ok, $jobId, $err] = ai_submit_sighting($media, (string)$caseId, (string)$sightingId);
if ($ok) {
    db()->prepare('INSERT INTO ai_jobs (id, job_type, case_id, sighting_id, status, submitted_by) VALUES (?, ?, ?, ?, "QUEUED", ?)')
        ->execute([$jobId, $media['kind_db'] === 'SIGHTING_VIDEO' ? 'PROCESS_VIDEO' : 'PROCESS_IMAGE', $caseId, $sightingId, current_user_id()]);
    echo json_encode(['ok' => true, 'sighting_id' => $sightingId, 'job_id' => $jobId]);
} else {
    // The sighting exists; processing failed with a clear error (no fake results)
    db()->prepare('INSERT INTO ai_jobs (id, job_type, case_id, sighting_id, status, error_message, submitted_by) VALUES (?, ?, ?, ?, "FAILED", ?, ?)')
        ->execute([uuid_v4(), $media['kind_db'] === 'SIGHTING_VIDEO' ? 'PROCESS_VIDEO' : 'PROCESS_IMAGE', $caseId, $sightingId, $err, current_user_id()]);
    echo json_encode(['ok' => true, 'sighting_id' => $sightingId, 'job_id' => '', 'warning' => 'Media stored but AI submission failed: ' . $err]);
}
