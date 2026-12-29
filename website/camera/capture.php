<?php
/**
 * FindTrack AI - capture console for one camera (getUserMedia).
 * Explicit consent -> session row -> JS capture (photo / short video) ->
 * upload -> sighting + AI processing. Session end logged on exit.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN, ROLE_INVESTIGATION);

$cameraId = $_GET['camera'] ?? '';
$pdo = db();
$stmt = $pdo->prepare('SELECT * FROM camera_sources WHERE id = ? AND is_active = 1 LIMIT 1');
$stmt->execute([$cameraId]);
$camera = $stmt->fetch();
if (!$camera) {
    flash('danger', 'Camera not found or inactive.');
    redirect(url('camera/index.php'));
}

$sessionId = null;
if ($_SERVER['REQUEST_METHOD'] === 'POST' && ($_POST['action'] ?? '') === 'start') {
    $sessionId = uuid_v4();
    $pdo->prepare(
        'INSERT INTO camera_sessions (id, camera_id, user_id, status, consent_given, client_info) VALUES (?, ?, ?, "ACTIVE", 1, ?)'
    )->execute([$sessionId, $cameraId, current_user_id(), substr((string)($_SERVER['HTTP_USER_AGENT'] ?? ''), 0, 480)]);
    $pdo->prepare(
        'INSERT INTO camera_access_logs (camera_id, session_id, user_id, action, details_json) VALUES (?, ?, ?, "SESSION_START", ?)'
    )->execute([$cameraId, $sessionId, current_user_id(), json_encode(['via' => 'capture console'])]);
    $pdo->prepare(
        'INSERT INTO consent_records (user_id, consent_type, case_id, reference_text, ip_address) VALUES (?, ?, NULL, ?, ?)'
    )->execute([current_user_id(), 'CAMERA_CAPTURE', 'Explicit consent given on capture console for session ' . $sessionId, client_ip()]);
    audit_log(current_user_id(), 'CAMERA_SESSION_START', 'camera', $camera['camera_code'], ['session' => $sessionId]);
}

if ($sessionId === null) {
    page_header('Camera consent', 'camera');
?>
<div class="row justify-content-center">
  <div class="col-lg-6">
    <div class="card shadow-sm">
      <div class="card-header fw-semibold">Start capture session - <?= e($camera['name']) ?></div>
      <div class="card-body">
        <div class="alert alert-warning small">
          <strong>Authorization and consent statement</strong><br>
          I confirm that:
          <ul class="mb-2">
            <li>I am authorized to use this camera source (<?= e($camera['camera_code']) ?> - <?= e(str_replace('_', ' ', $camera['type'])) ?>).</li>
            <li>People appearing in captures have been informed, or capture occurs in a location where I am authorized to operate.</li>
            <li>Media will be stored in the private portal storage and processed by the AI pipeline only for the authorized case I select.</li>
            <li>No hidden or background recording takes place: capture happens only while this page is open.</li>
          </ul>
          I do not access private CCTV systems without explicit authorization.
        </div>
        <form method="post">
          <?= csrf_field() ?>
          <input type="hidden" name="action" value="start">
          <div class="form-check mb-3">
            <input class="form-check-input" type="checkbox" id="consent" required>
            <label class="form-check-label small" for="consent">I have read and accept the consent statement above.</label>
          </div>
          <button class="btn btn-primary" <?= $camera ? '' : 'disabled' ?>>Start session</button>
          <a class="btn btn-outline-secondary" href="<?= url('camera/index.php') ?>">Cancel</a>
        </form>
      </div>
    </div>
  </div>
</div>
<?php
page_footer();
return;
}

$cases = user_case_list(current_roles(), current_user_id());
page_header('Capture - ' . $camera['name'], 'camera');
?>
<input type="hidden" id="sessionId" value="<?= e($sessionId) ?>">
<input type="hidden" id="cameraId" value="<?= e($cameraId) ?>">
<input type="hidden" id="cameraName" value="<?= e($camera['name']) ?>">
<input type="hidden" id="cameraType" value="<?= e($camera['type']) ?>">
<input type="hidden" id="maxVideoSeconds" value="<?= env_int('MAX_VIDEO_SECONDS', 120) ?>">

<div class="row g-4">
  <div class="col-lg-7">
    <div class="card shadow-sm mb-3">
      <div class="card-header d-flex justify-content-between">
        <span class="fw-semibold">Live preview - <?= e($camera['name']) ?></span>
        <span id="sessionStatus" class="badge bg-success">Session active</span>
      </div>
      <div class="card-body">
        <div class="position-relative bg-dark rounded overflow-hidden" style="min-height:320px">
          <video id="preview" autoplay playsinline muted class="w-100" style="max-height:480px;object-fit:contain"></video>
          <span id="recDot" class="badge bg-danger position-absolute top-0 end-0 m-2 d-none">REC</span>
        </div>
        <div class="row g-2 mt-2">
          <div class="col-8">
            <select id="deviceSelect" class="form-select form-select-sm"></select>
          </div>
          <div class="col-4 d-flex gap-2">
            <button id="btnStartCam" class="btn btn-sm btn-primary flex-fill">Start camera</button>
            <button id="btnStopCam" class="btn btn-sm btn-outline-danger flex-fill" disabled>Stop camera</button>
          </div>
        </div>
        <div class="row g-2 mt-2">
          <div class="col d-grid">
            <button id="btnPhoto" class="btn btn-success" disabled>Capture photo</button>
          </div>
          <div class="col d-grid">
            <button id="btnRecord" class="btn btn-success" disabled>Start recording</button>
          </div>
        </div>
        <canvas id="canvas" class="d-none"></canvas>
        <div id="captureNote" class="form-text mt-2" aria-live="polite"></div>
      </div>
    </div>
  </div>

  <div class="col-lg-5">
    <div class="card shadow-sm mb-3">
      <div class="card-header fw-semibold">Upload as sighting for case</div>
      <div class="card-body">
        <label class="form-label small">Select case *</label>
        <select id="caseSelect" class="form-select mb-2">
          <?php foreach ($cases as $c): ?>
            <option value="<?= (int)$c['id'] ?>"><?= e($c['case_code']) ?> - <?= e($c['person_full_name']) ?></option>
          <?php endforeach; ?>
        </select>
        <label class="form-label small">Sighting location</label>
        <input id="sightLoc" class="form-control mb-2" placeholder="e.g. City park gate">
        <div class="row g-2 mb-2">
          <div class="col-6"><input id="sightLat" class="form-control form-control-sm" placeholder="lat (optional)"></div>
          <div class="col-6"><input id="sightLng" class="form-control form-control-sm" placeholder="lng (optional)"></div>
          <div class="col-auto"><button id="btnGeo" class="btn btn-sm btn-outline-secondary" type="button">Use my GPS</button></div>
        </div>
        <label class="form-label small">Notes</label>
        <textarea id="sightNotes" class="form-control mb-2" rows="2"></textarea>
        <div class="small text-secondary mb-2">Captured media appears below; uploading sends it to the AI pipeline and creates a sighting marked <em>pending human verification</em>.</div>
        <div id="uploadList"></div>
      </div>
    </div>
    <div class="d-grid">
      <a id="endSession" class="btn btn-outline-danger" href="<?= url('camera/index.php') ?>">End session</a>
    </div>
  </div>
</div>
<script src="<?= url('assets/js/camera.js') ?>"></script>
<script>
window.addEventListener('load', () => window.ftCamera.init({
  uploadUrl: '<?= url('api/upload_capture.php') ?>',
  heartbeatUrl: '<?= url('api/camera_heartbeat.php') ?>',
  sessionId: '<?= e($sessionId) ?>'
}));
window.addEventListener('beforeunload', () => {
  navigator.sendBeacon('<?= url('api/end_session.php') ?>',
    new Blob([JSON.stringify({session_id: '<?= e($sessionId) ?>',
      csrf_token: document.querySelector('meta[name=csrf-token]').content})],
      {type: 'application/json'}));
});
</script>
<?php page_footer(); ?>
