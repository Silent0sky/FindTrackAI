<?php
/**
 * FindTrack AI - admin system health page (Apache/MySQL/AI/GPU/storage/Telegram).
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN);

$checks = [];

// Apache (we are serving through it right now)
$checks['Apache'] = ['ok' => true, 'info' => 'PHP ' . PHP_VERSION . ' | ' . ($_SERVER['SERVER_SOFTWARE'] ?? 'unknown')];

// MySQL
try {
    $v = db()->query('SELECT VERSION() v')->fetch()['v'];
    $checks['MySQL/MariaDB'] = ['ok' => true, 'info' => 'server ' . $v . ' | database "' . env('DB_NAME', 'findtrack') . '"'];
    $tables = (int)db()->query("SELECT COUNT(*) c FROM information_schema.tables WHERE table_schema = DATABASE()")->fetch()['c'];
    $checks['Schema'] = ['ok' => $tables >= 22, 'info' => $tables . ' tables present (22 expected)'];
} catch (Throwable $e) {
    $checks['MySQL/MariaDB'] = ['ok' => false, 'info' => $e->getMessage()];
}

// AI service
$ai = ai_health(6);
if ($ai['ok'] ?? false) {
    $checks['AI service (FastAPI :8001)'] = ['ok' => true, 'info' => 'version ' . ($ai['version'] ?? '') . ', uptime ' . ($ai['uptime_seconds'] ?? 0) . 's'];
    $checks['GPU / CUDA'] = ['ok' => true, 'info' => 'cuda=' . (!empty($ai['device']['cuda_available']) ? 'yes' : 'no')
        . ' | device=' . ($ai['device']['detector_device'] ?? '?')
        . ' | ' . ($ai['device']['gpu_name'] ?? 'CPU-only mode')];
    $checks['AI models'] = ['ok' => ($ai['models']['yolo']['ready'] ?? false) && ($ai['models']['features']['ready'] ?? false),
        'info' => 'yolo=' . (($ai['models']['yolo']['ready'] ?? false) ? 'ready' : 'loading/failed')
            . ' | features=' . ($ai['models']['features']['method'] ?? '?')];
} else {
    $checks['AI service (FastAPI :8001)'] = ['ok' => false, 'info' => $ai['error'] ?? 'unreachable - start it with scripts\start.bat'];
    $checks['GPU / CUDA'] = ['ok' => false, 'info' => 'unknown (AI service offline)'];
}

// Storage
$dirs = ['storage/private', 'storage/private/cases', 'storage/private/sightings', 'storage/private/ai_crops',
         'storage/private/ai_index', 'storage/temporary/uploads', 'storage/temporary/jobs', 'storage/logs'];
$storageOk = true;
foreach ($dirs as $d) {
    $abs = BASE_PATH . DIRECTORY_SEPARATOR . str_replace('/', DIRECTORY_SEPARATOR, $d);
    if (!is_dir($abs)) {
        @mkdir($abs, 0770, true);
    }
    if (!is_dir($abs)) {
        $storageOk = false;
    }
}
$diskFree = @disk_free_space(BASE_PATH) ?: 0;
$checks['Storage'] = ['ok' => $storageOk, 'info' => ($storageOk ? 'all directories writable, ' : 'some directories missing, ')
    . number_format($diskFree / 1024 / 1024 / 1024, 1) . ' GB free on ' . BASE_PATH];

// Telegram
$token = env('TELEGRAM_BOT_TOKEN', '');
$pendingTg = (int)db()->query("SELECT COUNT(*) c FROM notifications WHERE channel='TELEGRAM' AND status='PENDING'")->fetch()['c'];
$failedTg = (int)db()->query("SELECT COUNT(*) c FROM notifications WHERE channel='TELEGRAM' AND status='FAILED'")->fetch()['c'];
$checks['Telegram token'] = ['ok' => $token !== '' && str_contains($token, ':'), 'info' => $token !== '' ? 'configured in .env' : 'missing - see Admin > Telegram'];
$checks['Telegram queue'] = ['ok' => true, 'info' => $pendingTg . ' pending, ' . $failedTg . ' failed deliveries (bot must be running; FAILED often means the user never pressed Start)'];

page_header('System health', 'admin-health');
?>
<h1 class="h3 fw-bold mb-3">System health</h1>
<div class="card shadow-sm">
  <div class="table-responsive">
    <table class="table mb-0 align-middle">
      <thead><tr><th style="width:260px">Component</th><th style="width:90px">Status</th><th>Details</th></tr></thead>
      <tbody>
      <?php foreach ($checks as $name => [$ok, $info]): ?>
        <tr>
          <td class="fw-semibold"><?= e($name) ?></td>
          <td><?= $ok ? '<span class="badge bg-success">Online / OK</span>' : '<span class="badge bg-danger">Problem</span>' ?></td>
          <td class="small"><?= e($info) ?></td>
        </tr>
      <?php endforeach; ?>
      </tbody>
    </table>
  </div>
</div>

<div class="alert alert-secondary small mt-4">
  <strong>Tip:</strong> the same checks run from the command line with
  <code>C:\FindTrackAI\scripts\health_check.bat</code>. For hardware/GPU details run
  <code>python C:\FindTrackAI\scripts\detect_system.py</code>.
  Never expose MySQL (3306) or the AI service (8001) through the Cloudflare tunnel.
</div>
<?php page_footer(); ?>
