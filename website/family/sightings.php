<?php
/**
 * FindTrack AI - family: verified sightings only (privacy-safe).
 * Unverified AI candidates are NEVER shown to family members.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_login();

$caseId = (int)($_GET['case'] ?? 0);
if ($caseId && !can_access_case($caseId)) {
    http_response_code(403);
    exit('Forbidden');
}
$pdo = db();

if ($caseId) {
    $stmt = $pdo->prepare(
        'SELECT s.*, u.full_name AS reporter FROM sightings s
         LEFT JOIN users u ON u.id = s.reported_by
         WHERE s.case_id = ? AND s.status IN ("VERIFIED") ORDER BY s.occurred_at DESC LIMIT 50'
    );
    $stmt->execute([$caseId]);
    $rows = $stmt->fetchAll();
    $case = null;
    can_access_case($caseId, $case);
    page_header('Verified sightings', 'family');
?>
<div class="d-flex justify-content-between align-items-center mb-3">
  <h1 class="h3 fw-bold mb-0">Verified sightings - <?= e($case['person_full_name'] ?? '') ?></h1>
  <a class="btn btn-outline-secondary" href="<?= url('family/index.php') ?>">Back</a>
</div>
<div class="alert alert-warning small">
  Only sightings <strong>verified by a human reviewer</strong> appear here. AI candidate matches
  pending review are intentionally not shown to family members to avoid false hope.
</div>
<?php foreach ($rows as $s): ?>
  <div class="card shadow-sm mb-3">
    <div class="card-body">
      <div class="d-flex justify-content-between">
        <h2 class="h6 fw-bold"><?= e($s['location_label'] ?: 'Location not provided') ?></h2>
        <?= status_badge($s['status']) ?>
      </div>
      <p class="small mb-1"><strong>When:</strong> <?= e($s['occurred_at'] ?: $s['created_at']) ?></p>
      <p class="small mb-1"><strong>Source:</strong> <?= e(str_replace('_', ' ', $s['source_type'])) ?></p>
      <?php if ($s['notes']): ?><p class="small"><?= nl2br(e($s['notes'])) ?></p><?php endif; ?>
      <a class="btn btn-sm btn-outline-primary" href="<?= url('sightings/detail.php?id=' . (int)$s['id']) ?>">Details</a>
    </div>
  </div>
<?php endforeach; ?>
<?php if (!$rows): ?>
  <div class="alert alert-secondary">No verified sightings for this case yet.</div>
<?php endif; ?>
<?php
page_footer();
return;
}

// No case selected: list my cases
$cases = user_case_list(current_roles(), current_user_id());
page_header('Sightings', 'family');
?>
<h1 class="h3 fw-bold mb-3">My cases - verified sightings</h1>
<?php foreach ($cases as $c): ?>
  <div class="card shadow-sm mb-2">
    <div class="card-body py-3 d-flex justify-content-between align-items-center">
      <div>
        <strong><?= e($c['person_full_name']) ?></strong>
        <span class="font-monospace small text-secondary"><?= e($c['case_code']) ?></span>
        <?= status_badge($c['status']) ?>
      </div>
      <a class="btn btn-sm btn-outline-primary" href="<?= url('family/sightings.php?case=' . (int)$c['id']) ?>">View sightings</a>
    </div>
  </div>
<?php endforeach; ?>
<?php page_footer(); ?>
