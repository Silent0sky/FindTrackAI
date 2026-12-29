<?php
/**
 * FindTrack AI - admin dashboard: statistics + AI service + Telegram channel.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN);
db_ensure_public_columns();

$pdo = db();
$stats = [];
foreach ([
    'cases'            => 'SELECT COUNT(*) c FROM missing_person_cases',
    'active_missing'   => "SELECT COUNT(*) c FROM missing_person_cases WHERE status IN ('PENDING_APPROVAL','ACTIVE_MISSING','SIGHTING_RECEIVED','UNDER_REVIEW','PENDING_VERIFICATION')",
    'pending_sightings'=> "SELECT COUNT(*) c FROM sightings WHERE status = 'PENDING_REVIEW'",
    'ai_candidates'    => "SELECT COUNT(*) c FROM ai_match_candidates WHERE review_status = 'PENDING_REVIEW'",
    'verification'     => "SELECT COUNT(*) c FROM missing_person_cases WHERE status IN ('SIGHTING_RECEIVED','UNDER_REVIEW','PENDING_VERIFICATION')",
    'found'            => "SELECT COUNT(*) c FROM missing_person_cases WHERE status = 'VERIFIED_FOUND' OR (status = 'CLOSED' AND resolved_at IS NOT NULL)",
    'cameras'          => 'SELECT COUNT(*) c FROM camera_sources WHERE is_active = 1',
    'users'            => 'SELECT COUNT(*) c FROM users WHERE is_active = 1',
    'telegram_linked'  => 'SELECT COUNT(*) c FROM telegram_accounts WHERE is_active = 1',
    'jobs_failed'      => "SELECT COUNT(*) c FROM ai_jobs WHERE status = 'FAILED'",
] as $key => $sql) {
    try {
        $stats[$key] = (int)$pdo->query($sql)->fetch()['c'];
    } catch (Throwable) {
        $stats[$key] = -1;
    }
}

// Telegram channel status (token + channel id + last publication outcome)
$tokenSet = tg_configured();
$channelId = tg_channel_id();
$channelOn = tg_channel_enabled();
$pubRows = [];
try {
    $pubRows = $pdo->query(
        'SELECT p.*, c.case_code FROM telegram_publications p
         LEFT JOIN missing_person_cases c ON c.id = p.case_id
         ORDER BY p.updated_at DESC LIMIT 6'
    )->fetchAll();
} catch (Throwable) { $pubRows = []; }

$ai = ai_health(4);
$recentJobs = $pdo->query(
    "SELECT j.*, c.case_code FROM ai_jobs j LEFT JOIN missing_person_cases c ON c.id = j.case_id
     ORDER BY j.created_at DESC LIMIT 8"
)->fetchAll();

page_header('Admin dashboard', 'admin');
?>
<div class="d-flex justify-content-between align-items-center mb-4">
  <h1 class="h3 fw-bold mb-0">Admin dashboard</h1>
  <div class="d-flex gap-2">
    <a class="btn btn-primary" href="<?= url('admin/cases.php') ?>">Register case</a>
    <a class="btn btn-outline-secondary" href="<?= url('admin/health.php') ?>">System health</a>
  </div>
</div>

<div class="row g-3 mb-4">
  <?php
  $cards = [
    ['Total cases', $stats['cases'], 'secondary', 'admin/cases.php'],
    ['Active missing', $stats['active_missing'], 'primary', 'admin/cases.php'],
    ['Pending sightings', $stats['pending_sightings'], 'warning', 'sightings/index.php'],
    ['AI candidates (pending)', $stats['ai_candidates'], 'warning', 'admin/review.php'],
    ['Under verification', $stats['verification'], 'info', 'admin/cases.php'],
    ['Verified found', $stats['found'], 'success', 'admin/cases.php'],
    ['Users', $stats['users'], 'secondary', 'admin/users.php'],
    ['AI jobs failed', $stats['jobs_failed'], 'danger', 'admin/health.php'],
  ];
  foreach ($cards as [$label, $value, $cls, $href]): ?>
  <div class="col-6 col-md-3">
    <a class="text-decoration-none" href="<?= url($href) ?>">
    <div class="card shadow-sm h-100 border-start border-4 border-<?= $cls ?>">
      <div class="card-body py-3">
        <div class="text-secondary small"><?= e($label) ?></div>
        <div class="fs-3 fw-bold"><?= (int)$value ?></div>
      </div>
    </div>
    </a>
  </div>
  <?php endforeach; ?>
</div>

<div class="row g-4">
  <div class="col-lg-5">
    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">AI service</div>
      <div class="card-body">
        <?php if ($ai['ok'] ?? false): ?>
          <p class="mb-2"><span class="badge bg-success">Online</span>
            <span class="text-secondary ms-2">version <?= e($ai['version'] ?? '') ?></span></p>
          <ul class="list-group list-group-flush small">
            <li class="list-group-item d-flex justify-content-between"><span>Detector device</span><span class="fw-semibold"><?= e($ai['device']['detector_device'] ?? '?') ?></span></li>
            <li class="list-group-item d-flex justify-content-between"><span>CUDA available</span><span class="fw-semibold"><?= !empty($ai['device']['cuda_available']) ? 'Yes' : 'No' ?></span></li>
            <li class="list-group-item d-flex justify-content-between"><span>GPU</span><span class="fw-semibold"><?= e($ai['device']['gpu_name'] ?? 'none (CPU mode)') ?></span></li>
            <li class="list-group-item d-flex justify-content-between"><span>Feature method</span><span class="fw-semibold"><?= e($ai['models']['features']['method'] ?? '?') ?></span></li>
            <li class="list-group-item d-flex justify-content-between"><span>Queue</span><span class="fw-semibold"><?= e(json_encode($ai['queue'] ?? [])) ?></span></li>
          </ul>
        <?php else: ?>
          <div class="alert alert-danger mb-0">
            AI service is <strong>offline</strong>: <?= e($ai['error'] ?? 'unknown error') ?><br>
            Start it with <code>C:\FindTrackAI\scripts\start.bat</code>.
          </div>
        <?php endif; ?>
      </div>
    </div>

    <div class="card shadow-sm">
      <div class="card-header fw-semibold">Telegram</div>
      <div class="card-body">
        <ul class="list-group list-group-flush small mb-2">
          <li class="list-group-item d-flex justify-content-between">
            <span>Bot token</span>
            <?= $tokenSet ? '<span class="badge bg-success">Configured</span>' : '<span class="badge bg-danger">Missing</span>' ?>
          </li>
          <li class="list-group-item d-flex justify-content-between">
            <span>Public channel</span>
            <span class="font-monospace"><?= e($channelId ?: 'not set') ?></span>
          </li>
          <li class="list-group-item d-flex justify-content-between">
            <span>Public announcements</span>
            <?= $channelOn ? '<span class="badge bg-success">Enabled</span>' : '<span class="badge bg-secondary">Disabled</span>' ?>
          </li>
          <li class="list-group-item d-flex justify-content-between">
            <span>Family accounts linked</span><span class="fw-semibold"><?= (int)$stats['telegram_linked'] ?></span>
          </li>
        </ul>
        <a class="btn btn-sm btn-outline-primary" href="<?= url('admin/telegram.php') ?>">Configure Telegram &rarr;</a>
      </div>
    </div>
  </div>

  <div class="col-lg-7">
    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold d-flex justify-content-between">
        <span>Recent channel announcements</span><a href="<?= url('admin/telegram.php') ?>">Open Telegram &rarr;</a>
      </div>
      <div class="table-responsive">
        <table class="table table-sm mb-0 align-middle">
          <thead><tr><th>Case</th><th>Type</th><th>Status</th><th>Message ID</th><th>Updated</th></tr></thead>
          <tbody>
          <?php if (!$pubRows): ?>
            <tr><td colspan="5" class="text-center text-secondary py-4">No channel announcements yet.</td></tr>
          <?php endif; ?>
          <?php foreach ($pubRows as $p): ?>
            <tr>
              <td><?= e($p['case_code'] ?? 'test') ?></td>
              <td class="small"><?= e(str_replace('_', ' ', $p['announcement_type'])) ?></td>
              <td><?= status_badge($p['status']) ?></td>
              <td class="font-monospace small"><?= e($p['telegram_message_id'] ?? '-') ?></td>
              <td class="small text-secondary"><?= e($p['updated_at']) ?></td>
            </tr>
          <?php endforeach; ?>
          </tbody>
        </table>
      </div>
    </div>

    <div class="card shadow-sm">
      <div class="card-header fw-semibold d-flex justify-content-between">
        <span>Recent AI jobs</span><a href="<?= url('admin/review.php') ?>">Open AI review &rarr;</a>
      </div>
      <div class="table-responsive">
        <table class="table table-sm mb-0 align-middle">
          <thead><tr><th>Job</th><th>Case</th><th>Type</th><th>Status</th><th>Updated</th></tr></thead>
          <tbody>
          <?php if (!$recentJobs): ?>
            <tr><td colspan="5" class="text-center text-secondary py-4">No AI jobs yet.</td></tr>
          <?php endif; ?>
          <?php foreach ($recentJobs as $j): ?>
            <tr>
              <td class="font-monospace small"><?= e(substr($j['id'], 0, 10)) ?>&hellip;</td>
              <td><?= e($j['case_code'] ?? '-') ?></td>
              <td class="small"><?= e(str_replace('_', ' ', $j['job_type'])) ?></td>
              <td><?= status_badge($j['status']) ?></td>
              <td class="small text-secondary"><?= e($j['updated_at']) ?></td>
            </tr>
          <?php endforeach; ?>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</div>
<?php page_footer(); ?>
