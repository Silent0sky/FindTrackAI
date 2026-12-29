<?php
/**
 * FindTrack AI - PUBLIC case detail (no login required).
 * Renders ONLY fields approved for publication. The sighting timeline shows
 * VERIFIED sightings with city-level location and date - never reporter
 * contact details, private notes or AI candidate crops.
 */
require_once __DIR__ . '/../config/bootstrap.php';

if (!db_schema_ready()) {
    page_header('Case details', 'public-directory', true);
    echo '<div class="alert alert-secondary">The portal is being set up. Please check back later.</div>';
    page_footer();
    exit;
}
db_ensure_public_columns();

$caseId = (int)($_GET['id'] ?? 0);
$stmt = db()->prepare('SELECT * FROM missing_person_cases WHERE id = ? LIMIT 1');
$stmt->execute([$caseId]);
$case = $stmt->fetch();

// Only public, approved cases are reachable from the public site
if (!$case || (int)$case['is_public'] !== 1) {
    http_response_code(404);
    page_header('Case not found', 'public-directory', true);
    echo '<div class="alert alert-warning">This case does not exist or is not published. '
        . 'Go back to the <a href="' . url('public/missing-persons.php') . '">missing persons directory</a>.</div>';
    page_footer();
    exit;
}

$pdo = db();
$fields = explode(',', (string)$case['public_fields']);
$showAge    = in_array('AGE', $fields, true) && $case['person_age'] !== null;
$showGender = in_array('GENDER', $fields, true) && $case['person_gender'] !== 'UNKNOWN';
$photoId    = public_case_photo_id($caseId);
$isFoundState = $case['status'] === 'VERIFIED_FOUND'
             || ($case['status'] === 'CLOSED' && $case['resolved_at'] !== null);

// Public timeline: VERIFIED sightings only (privacy-safe columns)
$tStmt = $pdo->prepare(
    "SELECT location_label, occurred_at, status, created_at
     FROM sightings WHERE case_id = ? AND status = 'VERIFIED'
     ORDER BY COALESCE(occurred_at, created_at) DESC LIMIT 25"
);
$tStmt->execute([$caseId]);
$timeline = $tStmt->fetchAll();

page_header('Case ' . $case['case_code'], 'public-directory', true);
?>
<nav aria-label="breadcrumb">
  <ol class="breadcrumb small">
    <li class="breadcrumb-item"><a href="<?= url('public/missing-persons.php') ?>">Missing Persons</a></li>
    <li class="breadcrumb-item active" aria-current="page"><?= e($case['case_code']) ?></li>
  </ol>
</nav>

<?php if ($isFoundState): ?>
<div class="alert alert-success">
    <strong>Good news:</strong> this case has been verified as found by the investigation team
    <?php if ($case['resolved_at']): ?> on <?= e(date('d M Y', strtotime((string)$case['resolved_at']))) ?><?php endif; ?>.
    Identity was confirmed by human verification, not by AI alone.
</div>
<?php else: ?>
<div class="alert alert-warning small">
    This person is currently listed as <strong><?= e(str_replace('_', ' ', $case['status'])) ?></strong>.
    If you have seen them, please report it - every report is reviewed by a human investigator.
</div>
<?php endif; ?>

<div class="row g-4">
  <div class="col-lg-4">
    <div class="card shadow-sm mb-4 text-center">
      <div class="card-body">
        <?php if ($photoId): ?>
          <img class="img-fluid rounded" src="<?= url('media.php?f=' . $photoId) ?>" alt="Photo of <?= e($case['person_full_name']) ?>">
        <?php else: ?>
          <div class="d-flex align-items-center justify-content-center bg-body-tertiary rounded" style="height:220px">
            <span class="fs-1 text-secondary">&#128100;</span>
          </div>
        <?php endif; ?>
        <h1 class="h4 fw-bold mt-3 mb-0"><?= e($case['person_full_name']) ?></h1>
        <div class="font-monospace text-secondary small"><?= e($case['case_code']) ?></div>
        <div class="mt-2"><?= status_badge($case['status']) ?></div>
      </div>
    </div>

    <?php if (!$isFoundState): ?>
    <a class="btn btn-primary w-100 mb-3" href="<?= url('public/report-sighting.php?case=' . $caseId) ?>">
        I have seen this person - report a sighting
    </a>
    <?php endif; ?>

    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Published information</div>
      <ul class="list-group list-group-flush small">
        <?php if ($showAge): ?><li class="list-group-item"><strong>Age:</strong> <?= (int)$case['person_age'] ?></li><?php endif; ?>
        <?php if ($showGender): ?><li class="list-group-item"><strong>Gender:</strong> <?= e(ucfirst(strtolower((string)$case['person_gender']))) ?></li><?php endif; ?>
        <li class="list-group-item"><strong>Last seen (city / locality):</strong> <?= e($case['last_seen_location'] ?: 'not published') ?></li>
        <li class="list-group-item"><strong>Last seen date:</strong> <?= e($case['last_seen_datetime'] ? date('d M Y, H:i', strtotime((string)$case['last_seen_datetime'])) : 'not published') ?></li>
      </ul>
    </div>

    <?php if (!empty($case['public_description'])): ?>
    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Public description</div>
      <div class="card-body small"><?= nl2br(e($case['public_description'])) ?></div>
    </div>
    <?php endif; ?>
  </div>

  <div class="col-lg-8">
    <?php if ($case['last_seen_lat'] !== null && $case['last_seen_lng'] !== null): ?>
    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Last seen area (approximate)</div>
      <div class="card-body"><div id="publicMap" style="height: 280px"></div></div>
    </div>
    <?php endif; ?>

    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Public sighting timeline</div>
      <div class="card-body">
        <?php if (!$timeline): ?>
          <p class="text-secondary small mb-0">No verified public sighting updates for this case yet.
            Verified sightings appear here after a human review.</p>
        <?php else: ?>
        <ul class="list-group list-group-flush">
          <?php foreach ($timeline as $t): ?>
            <li class="list-group-item d-flex flex-wrap justify-content-between align-items-center gap-2">
              <div>
                <strong><?= e($t['location_label'] ?: 'Location withheld') ?></strong>
                <div class="text-secondary small">
                  <?= e($t['occurred_at'] ? date('d M Y, H:i', strtotime((string)$t['occurred_at'])) : date('d M Y', strtotime((string)$t['created_at']))) ?>
                </div>
              </div>
              <?= status_badge($t['status']) ?>
            </li>
          <?php endforeach; ?>
        </ul>
        <?php endif; ?>
        <p class="text-secondary small mt-3 mb-0">
          Only sightings verified by the investigation team are shown. Pending or rejected
          submissions and reporter identities are never published.
        </p>
      </div>
    </div>
  </div>
</div>

<?php if ($case['last_seen_lat'] !== null && $case['last_seen_lng'] !== null): ?>
<script>
window.addEventListener('load', function () {
  if (typeof L === 'undefined') return;
  var lat = <?= (float)$case['last_seen_lat'] ?>, lng = <?= (float)$case['last_seen_lng'] ?>;
  var map = L.map('publicMap').setView([lat, lng], 14);
  var tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {maxZoom: 19});
  tiles.on('tileerror', function(){ document.getElementById('publicMap').innerHTML =
    'Map tiles unavailable offline. Approximate coordinates: ' + lat + ', ' + lng; });
  tiles.addTo(map);
  L.marker([lat, lng]).addTo(map).bindPopup('Last seen area (approximate)');
});
</script>
<?php endif; ?>
<?php page_footer(); ?>
