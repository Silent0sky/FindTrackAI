<?php
/**
 * FindTrack AI - admin: camera source management + session/access logs.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN);

$pdo = db();

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $action = $_POST['action'] ?? '';
    if ($action === 'register') {
        $name = trim($_POST['name'] ?? '');
        $type = $_POST['type'] ?? 'OTHER';
        $loc = trim($_POST['location_label'] ?? '');
        $notes = trim($_POST['notes'] ?? '');
        if ($name === '' || !in_array($type, ['LAPTOP_WEBCAM', 'PHONE_BROWSER', 'EXTERNAL_USB', 'UPLOADED_MEDIA', 'OTHER'], true)) {
            flash('danger', 'Camera name and a valid type are required.');
        } else {
            $count = (int)$pdo->query('SELECT COUNT(*) c FROM camera_sources')->fetch()['c'] + 1;
            $code = sprintf('CAM-%04d', $count);
            $pdo->prepare(
                'INSERT INTO camera_sources (id, camera_code, name, type, owner_user_id, location_label, is_active, registered_by, notes)
                 VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)'
            )->execute([uuid_v4(), $code, $name, $type, current_user_id(), $loc ?: null, current_user_id(), $notes ?: null]);
            audit_log(current_user_id(), 'CAMERA_REGISTER', 'camera', $code, ['name' => $name, 'type' => $type]);
            flash('success', "Camera {$code} registered.");
        }
    } elseif ($action === 'toggle') {
        $camId = $_POST['camera_id'] ?? '';
        $pdo->prepare('UPDATE camera_sources SET is_active = 1 - is_active WHERE id = ?')->execute([$camId]);
        audit_log(current_user_id(), 'CAMERA_TOGGLE', 'camera', $camId, []);
        flash('success', 'Camera status updated.');
    }
    redirect(url('admin/cameras.php'));
}

$cameras = $pdo->query(
    'SELECT c.*, u.full_name AS owner,
            (SELECT MAX(started_at) FROM camera_sessions s WHERE s.camera_id = c.id) AS last_session
     FROM camera_sources c LEFT JOIN users u ON u.id = c.owner_user_id
     ORDER BY c.created_at DESC'
)->fetchAll();

$sessions = $pdo->query(
    'SELECT s.*, c.name AS camera_name, c.camera_code, u.full_name
     FROM camera_sessions s
     JOIN camera_sources c ON c.id = s.camera_id
     LEFT JOIN users u ON u.id = s.user_id
     ORDER BY s.started_at DESC LIMIT 25'
)->fetchAll();

$logs = $pdo->query(
    'SELECT l.*, c.camera_code, u.username
     FROM camera_access_logs l
     LEFT JOIN camera_sources c ON c.id = l.camera_id
     LEFT JOIN users u ON u.id = l.user_id
     ORDER BY l.created_at DESC LIMIT 25'
)->fetchAll();

// Live session registry from the AI service (heartbeats)
$aiCam = ai_camera_status(6);
page_header('Cameras', 'admin-cameras');
?>
<div class="d-flex justify-content-between align-items-center mb-3">
  <h1 class="h3 fw-bold mb-0">Camera management</h1>
  <a class="btn btn-outline-primary" href="<?= url('camera/index.php') ?>">Open capture console</a>
</div>

<div class="row g-4">
  <div class="col-lg-4">
    <div class="card shadow-sm">
      <div class="card-header fw-semibold">Register camera source</div>
      <div class="card-body">
        <form method="post">
          <?= csrf_field() ?><input type="hidden" name="action" value="register">
          <div class="mb-2"><label class="form-label">Name *</label><input class="form-control" name="name" required placeholder="e.g. Front desk laptop webcam"></div>
          <div class="mb-2">
            <label class="form-label">Type *</label>
            <select class="form-select" name="type">
              <option value="LAPTOP_WEBCAM">Laptop webcam</option>
              <option value="PHONE_BROWSER">Android phone browser</option>
              <option value="EXTERNAL_USB">External USB camera</option>
              <option value="UPLOADED_MEDIA">Uploaded media only</option>
              <option value="OTHER">Other (authorized)</option>
            </select>
          </div>
          <div class="mb-2"><label class="form-label">Location</label><input class="form-control" name="location_label" placeholder="e.g. City park gate"></div>
          <div class="mb-3"><label class="form-label">Notes</label><textarea class="form-control" name="notes" rows="2"></textarea></div>
          <button class="btn btn-primary w-100">Register</button>
        </form>
        <div class="form-text mt-3">Private CCTV integration is NOT supported by this prototype unless the owner gives explicit written authorization; recordings are used only through uploads.</div>
      </div>
    </div>
  </div>

  <div class="col-lg-8">
    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Registered cameras</div>
      <div class="table-responsive">
        <table class="table table-sm align-middle mb-0">
          <thead><tr><th>Code</th><th>Name</th><th>Type</th><th>Owner</th><th>Status</th><th>Last session</th><th></th></tr></thead>
          <tbody>
          <?php foreach ($cameras as $c): ?>
            <tr>
              <td class="font-monospace small"><?= e($c['camera_code']) ?></td>
              <td><?= e($c['name']) ?><br><span class="small text-secondary"><?= e($c['location_label'] ?? '') ?></span></td>
              <td class="small"><?= e(str_replace('_', ' ', $c['type'])) ?></td>
              <td class="small"><?= e($c['owner'] ?? '-') ?></td>
              <td><?= ((int)$c['is_active']) ? '<span class="badge bg-success">Active</span>' : '<span class="badge bg-secondary">Inactive</span>' ?></td>
              <td class="small text-secondary"><?= e($c['last_session'] ?? 'never') ?></td>
              <td>
                <form method="post"><?= csrf_field() ?>
                  <input type="hidden" name="action" value="toggle">
                  <input type="hidden" name="camera_id" value="<?= e($c['id']) ?>">
                  <button class="btn btn-sm btn-outline-<?= ((int)$c['is_active']) ? 'danger' : 'success' ?>">
                    <?= ((int)$c['is_active']) ? 'Deactivate' : 'Activate' ?>
                  </button>
                </form>
              </td>
            </tr>
          <?php endforeach; ?>
          </tbody>
        </table>
      </div>
    </div>

    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">AI service live sessions (heartbeats from capture pages)</div>
      <div class="card-body small">
        <?php if ($aiCam['ok'] ?? false): ?>
          <?php $live = $aiCam['active_sessions'] ?? []; ?>
          <?php if (!$live): ?><span class="text-secondary">No active capture sessions.</span><?php endif; ?>
          <ul class="mb-0">
          <?php foreach ($live as $s): ?>
            <li><span class="badge bg-success"><?= e($s['status']) ?></span>
              <?= e($s['camera_name'] ?: $s['camera_id']) ?> | operator <?= e($s['operator'] ?: '?') ?>
              | captures: <?= (int)$s['captures'] ?></li>
          <?php endforeach; ?>
          </ul>
        <?php else: ?>
          <span class="text-danger">AI service unreachable: <?= e($aiCam['error'] ?? '') ?></span>
        <?php endif; ?>
      </div>
    </div>

    <div class="row g-4">
      <div class="col-lg-6">
        <div class="card shadow-sm h-100">
          <div class="card-header fw-semibold">Recent capture sessions</div>
          <div class="table-responsive">
            <table class="table table-sm mb-0">
              <thead><tr><th>Camera</th><th>User</th><th>Started</th><th>Status</th><th>Consent</th></tr></thead>
              <tbody>
              <?php foreach ($sessions as $s): ?>
                <tr>
                  <td class="small"><?= e($s['camera_code']) ?></td>
                  <td class="small"><?= e($s['full_name'] ?? '-') ?></td>
                  <td class="small"><?= e($s['started_at']) ?></td>
                  <td><?= status_badge($s['status']) ?></td>
                  <td><?= ((int)$s['consent_given']) ? '<span class="badge bg-success">Yes</span>' : '<span class="badge bg-danger">No</span>' ?></td>
                </tr>
              <?php endforeach; ?>
              </tbody>
            </table>
          </div>
        </div>
      </div>
      <div class="col-lg-6">
        <div class="card shadow-sm h-100">
          <div class="card-header fw-semibold">Recent camera access logs</div>
          <div class="table-responsive">
            <table class="table table-sm mb-0">
              <thead><tr><th>Time</th><th>Camera</th><th>User</th><th>Action</th></tr></thead>
              <tbody>
              <?php foreach ($logs as $l): ?>
                <tr>
                  <td class="small text-secondary"><?= e($l['created_at']) ?></td>
                  <td class="small"><?= e($l['camera_code'] ?? '-') ?></td>
                  <td class="small"><?= e($l['username'] ?? '-') ?></td>
                  <td class="small"><?= e(str_replace('_', ' ', $l['action'])) ?></td>
                </tr>
              <?php endforeach; ?>
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  </div>
</div>
<?php page_footer(); ?>
