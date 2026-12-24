<?php
/**
 * FindTrack AI - AJAX: end a capture session (called from the End session
 * button and from a sendBeacon when the capture page closes).
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN, ROLE_INVESTIGATION);

header('Content-Type: application/json');

// sendBeacon posts with a non-standard content type; read raw JSON
$raw = file_get_contents('php://input');
$data = json_decode((string)$raw, true);
if (!is_array($data)) {
    $data = $_POST;
}

$sessionId = $data['session_id'] ?? '';
$token = $data['csrf_token'] ?? ($_SERVER['HTTP_X_CSRF_TOKEN'] ?? '');
$expected = $_SESSION['csrf_token'] ?? '';
if ($expected === '' || !is_string($token) || !hash_equals($expected, $token)) {
    http_response_code(403);
    echo json_encode(['ok' => false, 'error' => 'CSRF']);
    exit;
}

$stmt = db()->prepare('SELECT * FROM camera_sessions WHERE id = ? AND user_id = ? LIMIT 1');
$stmt->execute([$sessionId, current_user_id()]);
$session = $stmt->fetch();
if (!$session) {
    echo json_encode(['ok' => false, 'error' => 'Unknown session']);
    exit;
}

db()->prepare('UPDATE camera_sessions SET status = "CLOSED", ended_at = NOW() WHERE id = ?')->execute([$sessionId]);
db()->prepare('INSERT INTO camera_access_logs (camera_id, session_id, user_id, action) VALUES (?, ?, ?, "SESSION_END")')
    ->execute([$session['camera_id'], $sessionId, current_user_id()]);
ai_request('POST', '/camera-heartbeat', [
    'session_id' => $sessionId,
    'camera_id'  => $session['camera_id'],
    'operator'   => $_SESSION['username'] ?? '',
    'action'     => 'SESSION_END',
], [], 5);
audit_log(current_user_id(), 'CAMERA_SESSION_END', 'camera', (string)$session['camera_id'], ['session' => $sessionId]);
echo json_encode(['ok' => true]);
