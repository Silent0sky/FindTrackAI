<?php
/**
 * FindTrack AI - camera console: list registered cameras and start capture.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN, ROLE_INVESTIGATION);

$pdo = db();
$cameras = $pdo->query(
    'SELECT c.*, u.full_name AS owner FROM camera_sources c
     LEFT JOIN users u ON u.id = c.owner_user_id
     WHERE c.is_active = 1 ORDER BY c.created_at DESC'
)->fetchAll();

$mySessions = $pdo->prepare(
    'SELECT s.*, c.camera_code, c.name AS camera_name FROM camera_sessions s
     JOIN camera_sources c ON c.id = s.camera_id
     WHERE s.user_id = ? ORDER BY s.started_at DESC LIMIT 10'
);
$mySessions->execute([current_user_id()]);
$sessions = $mySessions->fetchAll();

$aiCam = ai_camera_status(5);
page_header('Camera console', 'camera');
?>
<div class="d-flex justify-content-between align-items-center mb-3">
  <h1 class="h3 fw-bold mb-0">Camera console</h1>
  <?php if (has_role(ROLE_ADMIN)): ?>
    <a class="btn btn-outline-secondary" href="<?= url('admin/cameras.php') ?>">Manage cameras (admin)</a>
  <?php endif; ?>
</div>

<div class="alert alert-info small">
  <strong>No hidden recording:</strong> capture runs only in this browser page while you keep it open,
  after you give explicit permission (the browser also asks for camera access) and you record only
  when you press the controls. Captured media is uploaded to the private portal storage and
  processed by the AI pipeline for the case you select.
</div>

<div class="row g-4">
  <div class="col-lg-7">
    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Registered cameras (active)</div>
      <div class="table-responsive">
        <table class="table table-sm align-middle mb-0">
          <thead><tr><th>Code</th><th>Name</th><th>Type</th><th>Owner</th><th>Location</th><th></th></tr></thead>
          <tbody>
          <?php if (!$cameras): ?>
            <tr><td colspan="6" class="text-secondary">No active cameras. Admin registers cameras under Admin &gt; Cameras.</td></tr>
          <?php endif; ?>
          <?php foreach ($cameras as $c): ?>
            <tr>
              <td class="font-monospace small"><?= e($c['camera_code']) ?></td>
              <td><?= e($c['name']) ?></td>
              <td class="small"><?= e(str_replace('_', ' ', $c['type'])) ?></td>
              <td class="small"><?= e($c['owner'] ?? '-') ?></td>
              <td class="small"><?= e($c['location_label'] ?? '-') ?></td>
              <td><a class="btn btn-sm btn-primary" href="<?= url('camera/capture.php?camera=' . urlencode($c['id'])) ?>">Capture</a></td>
            </tr>
          <?php endforeach; ?>
          </tbody>
        </table>
      </div>
    </div>

    <div class="card shadow-sm">
      <div class="card-header fw-semibold">My recent sessions</div>
      <div class="table-responsive">
        <table class="table table-sm mb-0">
          <thead><tr><th>Camera</th><th>Started</th><th>Ended</th><th>Status</th></tr></thead>
          <tbody>
          <?php foreach ($sessions as $s): ?>
            <tr>
              <td class="small"><?= e($s['camera_code']) ?> - <?= e($s['camera_name']) ?></td>
              <td class="small"><?= e($s['started_at']) ?></td>
              <td class="small"><?= e($s['ended_at'] ?? '-') ?></td>
              <td><?= status_badge($s['status']) ?></td>
            </tr>
          <?php endforeach; ?>
          </tbody>
        </table>
      </div>
    </div>
  </div>

  <div class="col-lg-5">
    <div class="card shadow-sm">
      <div class="card-header fw-semibold">Live sessions (AI service registry)</div>
      <div class="card-body small">
        <?php if ($aiCam['ok'] ?? false): ?>
          <?php $live = $aiCam['active_sessions'] ?? []; ?>
          <?php if (!$live): ?><span class="text-secondary">No active capture sessions right now.</span><?php endif; ?>
          <ul class="mb-0">
          <?php foreach ($live as $s): ?>
            <li><span class="badge bg-success">ONLINE</span> <?= e($s['camera_name'] ?: $s['camera_id']) ?> - operator <?= e($s['operator'] ?: '?') ?> - captures <?= (int)$s['captures'] ?></li>
          <?php endforeach; ?>
          </ul>
        <?php else: ?>
          <span class="text-danger">AI service unreachable: <?= e($aiCam['error'] ?? '') ?></span>
        <?php endif; ?>
        <div class="form-text mt-2">
          Note: browser cameras do not stream to the server. This registry tracks authorized capture
          sessions through their heartbeats while the capture page is open.
        </div>
      </div>
    </div>
  </div>
</div>
<?php page_footer(); ?>
