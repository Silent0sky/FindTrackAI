<?php
/**
 * FindTrack AI - sighting detail: live AI job status, candidates, map, timeline.
 * Family members see only their cases and never unverified candidate crops.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_login();

$sightingId = (int)($_GET['id'] ?? 0);
$stmt = db()->prepare('SELECT * FROM sightings WHERE id = ? LIMIT 1');
$stmt->execute([$sightingId]);
$sighting = $stmt->fetch();
if (!$sighting || !can_access_case((int)$sighting['case_id'], $case)) {
    http_response_code(404);
    exit('Sighting not found');
}
$isReviewer = has_role(ROLE_ADMIN) || has_role(ROLE_INVESTIGATION);
$pdo = db();

// Reviewer actions: approve / reject / send back to review (human decision,
// independent of the AI candidates)
if ($_SERVER['REQUEST_METHOD'] === 'POST' && $isReviewer) {
    $action = $_POST['action'] ?? '';
    if (in_array($action, ['verify', 'reject', 'reopen'], true)) {
        $newStatus = $action === 'verify' ? 'VERIFIED' : ($action === 'reject' ? 'REJECTED' : 'UNDER_REVIEW');
        if ($sighting['status'] !== $newStatus) {
            $pdo->prepare('UPDATE sightings SET status = ? WHERE id = ?')->execute([$newStatus, $sightingId]);
            audit_log(current_user_id(), 'SIGHTING_REVIEW', 'sighting', (string)$sightingId, ['status' => $newStatus]);
            flash('success', 'Sighting marked ' . str_replace('_', ' ', strtolower($newStatus)) . '.');
        }
    }
    redirect(url('sightings/detail.php?id=' . $sightingId));
}

$mediaStmt = $pdo->prepare('SELECT * FROM media_files WHERE id = ?');
$mediaStmt->execute([$sighting['media_file_id']]);
$media = $mediaStmt->fetch();

$jobStmt = $pdo->prepare('SELECT * FROM ai_jobs WHERE sighting_id = ? ORDER BY created_at DESC LIMIT 1');
$jobStmt->execute([$sightingId]);
$job = $jobStmt->fetch();

$analysis = null;
if ($job) {
    $a = $pdo->prepare('SELECT * FROM ai_analysis WHERE job_id = ?');
    $a->execute([$job['id']]);
    $analysis = $a->fetch();
}

$candStmt = $pdo->prepare(
    'SELECT m.*, ref.id AS ref_id, crop.id AS crop_id, u.full_name AS reviewer, rd.decision, rd.reason
     FROM ai_match_candidates m
     LEFT JOIN media_files ref ON ref.id = m.reference_media_id
     LEFT JOIN media_files crop ON crop.id = m.crop_media_id
     LEFT JOIN review_decisions rd ON rd.candidate_id = m.id
     LEFT JOIN users u ON u.id = rd.reviewer_id
     WHERE m.sighting_id = ? ORDER BY m.similarity DESC'
);
$candStmt->execute([$sightingId]);
$candidates = $candStmt->fetchAll();

page_header('Sighting #' . $sightingId, 'sightings');
?>
<div class="d-flex flex-wrap justify-content-between align-items-center mb-3 gap-2">
  <div>
    <h1 class="h3 fw-bold mb-0">Sighting #<?= (int)$sightingId ?>
      <span class="font-monospace fs-6 text-secondary"><?= e($case['case_code']) ?> - <?= e($case['person_full_name']) ?></span></h1>
    <?= status_badge($sighting['status']) ?>
    <?php if (!empty($sighting['reference_code'])): ?>
      <span class="font-monospace small text-secondary">Ref: <?= e($sighting['reference_code']) ?></span>
    <?php endif; ?>
  </div>
  <div class="d-flex gap-2">
    <?php if ($isReviewer): ?>
      <a class="btn btn-outline-primary" href="<?= url('investigation/case_review.php?id=' . (int)$case['id']) ?>">Case review</a>
    <?php else: ?>
      <a class="btn btn-outline-secondary" href="<?= url('family/sightings.php?case=' . (int)$case['id']) ?>">Back</a>
    <?php endif; ?>
  </div>
</div>

<?php if ($isReviewer && in_array($sighting['status'], ['PENDING_REVIEW', 'UNDER_REVIEW'], true)): ?>
<div class="card shadow-sm mb-3 border-warning">
  <div class="card-header fw-semibold small">Human review decision (required - the AI never approves sightings)</div>
  <div class="card-body py-2">
    <form method="post" class="d-flex flex-wrap gap-2 align-items-center">
      <?= csrf_field() ?>
      <button class="btn btn-sm btn-success" name="action" value="verify">Approve sighting</button>
      <button class="btn btn-sm btn-danger" name="action" value="reject">Reject sighting</button>
      <?php if ($sighting['status'] === 'UNDER_REVIEW'): ?>
        <button class="btn btn-sm btn-outline-secondary" name="action" value="reopen">Back to pending</button>
      <?php endif; ?>
      <span class="small text-secondary">Approving confirms the sighting is genuine (location/time plausible). Identity verification happens on the AI review page.</span>
    </form>
  </div>
</div>
<?php endif; ?>

<div class="row g-4">
  <div class="col-lg-5">
    <div class="card shadow-sm mb-3">
      <div class="card-header fw-semibold">Sighting media</div>
      <div class="card-body text-center">
        <?php if ($media && $media['kind'] === 'SIGHTING_PHOTO'): ?>
          <img class="img-fluid rounded" src="<?= url('media.php?f=' . (int)$media['id']) ?>" alt="sighting photo">
        <?php elseif ($media && $media['kind'] === 'SIGHTING_VIDEO'): ?>
          <video class="w-100" controls src="<?= url('media.php?f=' . (int)$media['id']) ?>"></video>
        <?php else: ?>
          <p class="text-secondary">No media attached.</p>
        <?php endif; ?>
      </div>
    </div>

    <div class="card shadow-sm mb-3">
      <div class="card-header fw-semibold">Details</div>
      <ul class="list-group list-group-flush small">
        <li class="list-group-item"><strong>Location:</strong> <?= e($sighting['location_label'] ?? '-') ?></li>
        <li class="list-group-item"><strong>Occurred at:</strong> <?= e($sighting['occurred_at'] ?? '-') ?></li>
        <li class="list-group-item"><strong>Source:</strong> <?= e(str_replace('_', ' ', $sighting['source_type'])) ?><?= !empty($sighting['reference_code']) ? ' (ref ' . e($sighting['reference_code']) . ')' : '' ?></li>
        <?php if ($isReviewer && $sighting['source_type'] === 'PUBLIC_WEB'): ?>
          <li class="list-group-item"><strong>Public reporter:</strong> <?= e($sighting['reporter_name'] ?: 'anonymous') ?>
            <?= $sighting['reporter_contact'] ? ' - ' . e($sighting['reporter_contact']) : '' ?>
            <span class="text-secondary">(never published)</span></li>
        <?php endif; ?>
        <li class="list-group-item"><strong>Notes:</strong> <?= nl2br(e($sighting['notes'] ?? '-')) ?></li>
        <li class="list-group-item"><strong>Submitted:</strong> <?= e($sighting['created_at']) ?></li>
      </ul>
    </div>

    <?php if ($sighting['lat'] !== null && $sighting['lng'] !== null): ?>
    <div class="card shadow-sm mb-3">
      <div class="card-header fw-semibold">Location map</div>
      <div id="sightMap" style="height: 260px"></div>
    </div>
    <?php endif; ?>
  </div>

  <div class="col-lg-7">
    <div class="card shadow-sm mb-3">
      <div class="card-header fw-semibold d-flex justify-content-between">
        <span>AI processing</span>
        <?php if ($job): ?><span class="small text-secondary" id="pollState"></span><?php endif; ?>
      </div>
      <div class="card-body">
        <?php if (!$job): ?>
          <p class="text-secondary mb-0">No AI job submitted for this sighting.</p>
        <?php else: ?>
          <div class="d-flex align-items-center gap-2 mb-2">
            <span id="jobStatus"><?= status_badge($job['status']) ?></span>
            <span class="small text-secondary" id="jobProgress"><?= e($job['progress_message'] ?? '') ?></span>
          </div>
          <?php if ($job['error_message']): ?>
            <div class="alert alert-danger small mb-2"><strong>Processing failed:</strong> <?= e($job['error_message']) ?>
              <div class="text-secondary">No similarity results are generated when processing fails - never fabricated.</div>
            </div>
          <?php endif; ?>
          <?php if ($analysis): ?>
            <ul class="list-unstyled small mb-0">
              <li><strong>Frames analyzed:</strong> <?= (int)$analysis['frames_analyzed'] ?></li>
              <li><strong>Persons detected:</strong> <?= (int)$analysis['persons_detected'] ?></li>
              <li><strong>Feature method:</strong> <?= e($analysis['feature_method']) ?></li>
              <li><strong>Device:</strong> <?= e($analysis['device_used']) ?></li>
              <li><strong>Processing time:</strong> <?= (int)($analysis['processing_ms'] / 1000) ?>s</li>
            </ul>
          <?php endif; ?>
          <?php if (in_array($job['status'], ['QUEUED', 'PROCESSING'], true) && $isReviewer): ?>
            <div class="form-text">This page polls the job status every 4 seconds and ingests results automatically.</div>
          <?php endif; ?>
        <?php endif; ?>
      </div>
    </div>

    <div class="card shadow-sm mb-3">
      <div class="card-header fw-semibold">Candidate matches (AI output - human verification required)</div>
      <div class="card-body">
        <?php if (!$candidates && (!$job || $job['status'] !== 'COMPLETED')): ?>
          <p class="text-secondary small mb-0">Candidates appear here after the AI job completes.</p>
        <?php elseif (!$candidates && $job && $job['status'] === 'COMPLETED'): ?>
          <p class="text-secondary small mb-0">Job completed: no candidate matches passed matching.
            (<?= e($analysis ? ((int)$analysis['persons_detected'] . ' persons detected') : 'details above') ?>)</p>
        <?php endif; ?>
        <div class="row g-3">
          <?php foreach ($candidates as $c): ?>
            <div class="col-md-6 <?= $isReviewer ? '' : '' ?>">
              <div class="card h-100 <?= $c['review_status'] === 'PENDING_REVIEW' ? 'border-warning' : ($c['review_status'] === 'VERIFIED' ? 'border-success' : 'border-secondary') ?>">
                <div class="card-body">
                  <div class="d-flex justify-content-between mb-2">
                    <?= status_badge($c['review_status']) ?>
                    <span class="fw-semibold"><?= format_similarity($c['similarity']) ?></span>
                  </div>
                  <?php if ($isReviewer): ?>
                    <div class="row g-2 mb-2">
                      <div class="col-6">
                        <?php if ($c['crop_id']): ?>
                          <img class="img-thumbnail w-100" style="max-height:170px" src="<?= url('media.php?f=' . (int)$c['crop_id']) ?>" alt="candidate crop">
                        <?php else: ?><span class="small text-danger">crop missing</span><?php endif; ?>
                      </div>
                      <div class="col-6">
                        <?php if ($c['ref_id']): ?>
                          <img class="img-thumbnail w-100" style="max-height:170px" src="<?= url('media.php?f=' . (int)$c['ref_id']) ?>" alt="reference">
                        <?php endif; ?>
                      </div>
                    </div>
                  <?php else: ?>
                    <p class="small text-secondary">Candidate crops are visible to authorized reviewers only until verification.</p>
                  <?php endif; ?>
                  <div class="small">
                    <strong>Similarity:</strong> <?= format_similarity($c['similarity']) ?>
                    (visual similarity, <strong>not</strong> identity probability)<br>
                    <?php if ((float)$c['frame_ts_seconds'] > 0): ?><strong>Frame:</strong> <?= e((string)$c['frame_ts_seconds']) ?>s<br><?php endif; ?>
                    <?php if ($c['decision']): ?><strong>Decision:</strong> <?= e($c['decision']) ?> by <?= e($c['reviewer'] ?? '') ?>
                      <?php if ($c['reason']): ?> - "<?= e($c['reason']) ?>"<?php endif; ?><br><?php endif; ?>
                  </div>
                </div>
              </div>
            </div>
          <?php endforeach; ?>
        </div>
      </div>
    </div>
  </div>
</div>

<script>
<?php if ($job && in_array($job['status'], ['QUEUED', 'PROCESSING'], true) && $isReviewer): ?>
window.ftPollJob(<?= $sightingId ?>, '<?= url('api/job_poll.php') ?>', <?= in_array($job['status'], ['QUEUED', 'PROCESSING'], true) ? 'true' : 'false' ?>);
<?php endif; ?>
<?php if ($sighting['lat'] !== null && $sighting['lng'] !== null): ?>
window.addEventListener('load', function () {
  if (typeof L === 'undefined') return;
  var lat = <?= (float)$sighting['lat'] ?>, lng = <?= (float)$sighting['lng'] ?>;
  var map = L.map('sightMap').setView([lat, lng], 15);
  var tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {maxZoom: 19});
  tiles.on('tileerror', function(){ document.getElementById('sightMap').innerHTML = 'Map tiles unavailable offline. Coords: ' + lat + ', ' + lng; });
  tiles.addTo(map);
  L.marker([lat, lng]).addTo(map).bindPopup('Sighting location');
});
<?php endif; ?>
</script>
<?php page_footer(); ?>
