<?php
/**
 * FindTrack AI - sightings list (all cases the user may access).
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_login();

$pdo = db();
$cases = user_case_list(current_roles(), current_user_id());
$caseIds = array_map(fn ($c) => (int)$c['id'], $cases);

$rows = [];
if ($caseIds) {
    $in = implode(',', $caseIds);
    $rows = $pdo->query(
        "SELECT s.*, c.case_code, c.person_full_name, u.username AS reporter
         FROM sightings s
         JOIN missing_person_cases c ON c.id = s.case_id
         LEFT JOIN users u ON u.id = s.reported_by
         WHERE s.case_id IN ({$in}) ORDER BY s.created_at DESC LIMIT 100"
    )->fetchAll();
}

page_header('Sightings', 'sightings');
?>
<div class="d-flex justify-content-between align-items-center mb-3">
  <h1 class="h3 fw-bold mb-0">Sightings</h1>
  <a class="btn btn-primary" href="<?= url('sightings/upload.php') ?>">Submit sighting</a>
</div>
<div class="card shadow-sm">
  <div class="table-responsive">
    <table class="table table-hover align-middle mb-0">
      <thead><tr><th>#</th><th>Case</th><th>Location</th><th>Occurred</th><th>Source</th><th>Status</th><th>Reporter</th><th></th></tr></thead>
      <tbody>
      <?php if (!$rows): ?>
        <tr><td colspan="8" class="text-center text-secondary py-4">No sightings yet.</td></tr>
      <?php endif; ?>
      <?php foreach ($rows as $s): ?>
        <tr>
          <td><?= (int)$s['id'] ?></td>
          <td class="small"><span class="font-monospace"><?= e($s['case_code']) ?></span><br><?= e($s['person_full_name']) ?></td>
          <td><?= e($s['location_label'] ?? '-') ?></td>
          <td class="small"><?= e($s['occurred_at'] ?? $s['created_at']) ?></td>
          <td class="small"><?= e(str_replace('_', ' ', $s['source_type'])) ?></td>
          <td><?= status_badge($s['status']) ?></td>
          <td class="small"><?= e($s['reporter'] ?? '-') ?></td>
          <td><a class="btn btn-sm btn-outline-primary" href="<?= url('sightings/detail.php?id=' . (int)$s['id']) ?>">Open</a></td>
        </tr>
      <?php endforeach; ?>
      </tbody>
    </table>
  </div>
</div>
<?php page_footer(); ?>
