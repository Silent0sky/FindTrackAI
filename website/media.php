<?php
/**
 * FindTrack AI - media streaming with two access levels.
 *
 * 1. PUBLIC  : a case reference photo explicitly approved for publication
 *              (is_public = 1) that belongs to a publicly approved case
 *              (is_public = 1) - served WITHOUT login for the public
 *              directory. Only CASE_REFERENCE kind qualifies.
 * 2. PRIVATE : everything else - authentication + case-level authorization.
 * Files are never directly reachable over HTTP; media.php is the only route.
 */
require_once __DIR__ . '/config/bootstrap.php';

$mediaId = (int)($_GET['f'] ?? 0);
if ($mediaId <= 0) {
    http_response_code(400);
    exit('Bad request');
}

$stmt = db()->prepare('SELECT * FROM media_files WHERE id = ? LIMIT 1');
$stmt->execute([$mediaId]);
$media = $stmt->fetch();
if (!$media) {
    http_response_code(404);
    exit('Not found');
}

$isPublicCasePhoto = false;
if ((int)$media['is_public'] === 1 && $media['kind'] === 'CASE_REFERENCE' && $media['case_id'] !== null) {
    db_ensure_public_columns();
    $c = db()->prepare('SELECT is_public FROM missing_person_cases WHERE id = ? LIMIT 1');
    $c->execute([(int)$media['case_id']]);
    $isPublicCasePhoto = ((int)($c->fetchColumn() ?: 0)) === 1;
}

if (!$isPublicCasePhoto) {
    if (!is_logged_in()) {
        header('Location: ' . app_base_url() . '/login.php');
        exit;
    }
    // Authorization rules
    if ($media['case_id'] !== null && !can_access_case((int)$media['case_id'])) {
        http_response_code(403);
        exit('Forbidden');
    }
    // Candidate crops are sensitive: only admin/officer until a decision exists
    if ($media['kind'] === 'CROP_CANDIDATE') {
        if (!has_role(ROLE_ADMIN) && !has_role(ROLE_INVESTIGATION)) {
            http_response_code(403);
            exit('Forbidden - candidate crops are only visible to reviewers');
        }
    }
    audit_log(current_user_id(), 'MEDIA_VIEW', 'media', (string)$mediaId, ['kind' => $media['kind']]);
}

// Resolve the stored relative path. Two conventions exist in media_files:
//   1. "private/{cases|sightings}/<caseId>/<uuid>.<ext>"  - PHP uploads
//      (store_private_upload) land inside storage/private/<same path>
//   2. "ai_crops/<jobId>/<crop>.jpg"                      - AI crops land
//      inside storage/private/ai_crops/<same path>
// Try each root and keep the first file that actually exists; then verify
// the final path stayed inside storage/private (defence against any `..`
// that could ever end up in the column).
$rel = str_replace('/', DIRECTORY_SEPARATOR, (string)$media['storage_path']);
if (str_contains($rel, '..')) {
    http_response_code(400);
    exit('Bad request');
}
$candidates = [
    STORAGE_PATH . DIRECTORY_SEPARATOR . $rel, // PHP uploads ("private/...")
    PRIVATE_PATH . DIRECTORY_SEPARATOR . $rel, // AI crops ("ai_crops/...")
    BASE_PATH . DIRECTORY_SEPARATOR . $rel,    // legacy full "storage/..." paths
];
$abs = null;
foreach ($candidates as $candidate) {
    if (is_file($candidate)) {
        $abs = $candidate;
        break;
    }
}
if ($abs !== null) {
    $privateRoot = realpath(PRIVATE_PATH) ?: PRIVATE_PATH;
    if (strpos((string)realpath($abs), $privateRoot) !== 0) {
        http_response_code(400);
        exit('Bad request');
    }
}
if ($abs === null) {
    http_response_code(404);
    exit('File missing from private storage');
}

header('Content-Type: ' . ($media['mime_type'] ?: 'application/octet-stream'));
header('Content-Length: ' . filesize($abs));
header('X-Content-Type-Options: nosniff');
header('Cache-Control: ' . ($isPublicCasePhoto ? 'public, max-age=300' : 'private, max-age=0, no-store'));
header('Content-Disposition: inline; filename="' . basename($abs) . '"');
readfile($abs);
