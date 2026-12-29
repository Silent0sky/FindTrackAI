<?php
/**
 * FindTrack AI - AJAX: capture session heartbeat -> AI service registry.
 * Lets /camera-status and the admin camera page show live sessions.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN, ROLE_INVESTIGATION);

header('Content-Type: application/json');

$sessionId = $_POST['session_id'] ?? '';
$cameraId = $_POST['camera_id'] ?? '';
$action = $_POST['action'] ?? 'HEARTBEAT';

$sessionStmt = db()->prepare('SELECT * FROM camera_sessions WHERE id = ? AND user_id = ? LIMIT 1');
$sessionStmt->execute([$sessionId, current_user_id()]);
$session = $sessionStmt->fetch();
if (!$session || $session['camera_id'] !== $cameraId) {
    http_response_code(403);
    echo json_encode(['ok' => false, 'error' => 'Unknown session']);
    exit;
}

$cameraStmt = db()->prepare('SELECT camera_code, name, type FROM camera_sources WHERE id = ?');
$cameraStmt->execute([$cameraId]);
$camera = $cameraStmt->fetch();

$res = ai_request('POST', '/camera-heartbeat', [
    'session_id'  => $sessionId,
    'camera_id'   => $cameraId,
    'camera_name' => $camera['name'] ?? '',
    'camera_type' => $camera['type'] ?? '',
    'operator'    => $_SESSION['username'] ?? '',
    'action'      => $action,
], [], 10);

if (in_array($action, ['CAPTURE_PHOTO', 'RECORD_VIDEO'], true)) {
    db()->prepare('INSERT INTO camera_access_logs (camera_id, session_id, user_id, action) VALUES (?, ?, ?, ?)')
        ->execute([$cameraId, $sessionId, current_user_id(), $action]);
}
echo json_encode(['ok' => (bool)($res['ok'] ?? false)]);
