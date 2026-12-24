<?php
/**
 * FindTrack AI - AJAX: quick synchronous AI compare (test image vs case index).
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN, ROLE_INVESTIGATION);

header('Content-Type: application/json');

$caseId = (int)($_POST['case_id'] ?? 0);
if ($caseId <= 0 || !can_access_case($caseId)) {
    http_response_code(403);
    echo json_encode(['ok' => false, 'error' => 'No access to this case']);
    exit;
}
if (!isset($_FILES['file']) || $_FILES['file']['error'] !== UPLOAD_ERR_OK) {
    http_response_code(400);
    echo json_encode(['ok' => false, 'error' => 'No file uploaded']);
    exit;
}

$maxMb = env_int('MAX_IMAGE_MB', 15);
if ((int)$_FILES['file']['size'] > $maxMb * 1024 * 1024) {
    http_response_code(413);
    echo json_encode(['ok' => false, 'error' => "Image exceeds {$maxMb} MB"]);
    exit;
}

$finfo = new finfo(FILEINFO_MIME_TYPE);
if (!in_array($finfo->file($_FILES['file']['tmp_name']), ALLOWED_IMAGE_MIME, true)) {
    http_response_code(415);
    echo json_encode(['ok' => false, 'error' => 'Only JPG/PNG/WebP images allowed']);
    exit;
}

$tmpPath = STORAGE_PATH . DIRECTORY_SEPARATOR . 'temporary' . DIRECTORY_SEPARATOR . 'uploads'
    . DIRECTORY_SEPARATOR . 'qc_' . uuid_v4() . '.jpg';
if (!move_uploaded_file($_FILES['file']['tmp_name'], $tmpPath)) {
    echo json_encode(['ok' => false, 'error' => 'Could not stage upload']);
    exit;
}

$res = ai_compare_candidate((string)$caseId, $tmpPath);
@unlink($tmpPath);

if (!($res['ok'] ?? false)) {
    echo json_encode(['ok' => false, 'error' => $res['error'] ?? $res['detail'] ?? 'AI service error']);
    exit;
}

audit_log(current_user_id(), 'AI_QUICK_COMPARE', 'case', (string)$caseId, []);
echo json_encode([
    'ok' => true,
    'data' => [
        'persons_detected' => (int)($res['persons_detected'] ?? 0),
        'feature_method'   => $res['feature_method'] ?? '',
        'device_used'      => $res['device_used'] ?? '',
        'case_index'       => $res['case_index'] ?? [],
        'top_matches'      => $res['top_matches'] ?? [],
    ],
]);
