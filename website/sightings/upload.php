<?php
/**
 * FindTrack AI - submit a sighting: photo/video upload with consent,
 * stored privately and submitted to the AI pipeline.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_login();

$pdo = db();
$preselect = (int)($_GET['case'] ?? 0);
$cases = user_case_list(current_roles(), current_user_id());
if (!$cases) {
    flash('warning', 'You need access to at least one case before submitting sightings.');
    redirect(url('dashboard/index.php'));
}

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $caseId = (int)($_POST['case_id'] ?? 0);
    $loc = trim($_POST['location_label'] ?? '');
    $lat = ($_POST['lat'] ?? '') !== '' ? (float)$_POST['lat'] : null;
    $lng = ($_POST['lng'] ?? '') !== '' ? (float)$_POST['lng'] : null;
    $occurred = $_POST['occurred_at'] ?? '';
    $notes = trim($_POST['notes'] ?? '');
    $cameraId = trim($_POST['camera_id'] ?? '');

    if (!can_access_case($caseId)) {
        flash('danger', 'No access to that case.');
    } elseif (!isset($_POST['consent'])) {
        flash('danger', 'You must accept the data-processing consent before submitting.');
    } elseif (!isset($_FILES['media']) || $_FILES['media']['error'] !== UPLOAD_ERR_OK) {
        flash('danger', 'Choose a photo or video file to upload.');
    } else {
        $isVideo = str_starts_with((string)($_FILES['media']['type'] ?? ''), 'video/');
        $kind = $isVideo ? 'video' : 'photo';
        $media = store_private_upload('media', $kind, $caseId, current_user_id(), (string)$_FILES['media']['name']);
        if ($media) {
            $sourceType = $isVideo ? 'VIDEO_UPLOAD' : 'PHOTO_UPLOAD';
            $ref = next_sighting_reference($pdo);
            $stmt = $pdo->prepare(
                'INSERT INTO sightings (case_id, reported_by, source_type, camera_id, location_label, lat, lng, occurred_at, notes, status, reference_code, media_file_id)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, "PENDING_REVIEW", ?, ?)'
            );
            $stmt->execute([
                $caseId, current_user_id(), $sourceType, $cameraId ?: null,
                $loc ?: null, $lat, $lng, $occurred ?: null, $notes ?: null, $ref, $media['id'],
            ]);
            $sightingId = (int)$pdo->lastInsertId();
            $pdo->prepare('INSERT INTO consent_records (user_id, consent_type, case_id, reference_text, ip_address) VALUES (?, ?, ?, ?, ?)')
                ->execute([current_user_id(), 'SIGHTING_SUBMISSION', $caseId, 'Upload sighting #' . $sightingId, client_ip()]);
            audit_log(current_user_id(), 'SIGHTING_CREATE', 'sighting', (string)$sightingId, ['case' => $caseId, 'via' => 'upload']);

            // An active case with a new sighting moves to SIGHTING_RECEIVED
            $st = $pdo->prepare('SELECT status FROM missing_person_cases WHERE id = ?');
            $st->execute([$caseId]);
            if (($st->fetchColumn() ?: '') === 'ACTIVE_MISSING') {
                change_case_status($caseId, 'SIGHTING_RECEIVED', current_user_id(), 'Sighting ' . $ref . ' submitted');
            }

            [$ok, $jobId, $err] = ai_submit_sighting($media, (string)$caseId, (string)$sightingId);
            if ($ok) {
                $pdo->prepare('INSERT INTO ai_jobs (id, job_type, case_id, sighting_id, status, submitted_by) VALUES (?, ?, ?, ?, "QUEUED", ?)')
                    ->execute([$jobId, $isVideo ? 'PROCESS_VIDEO' : 'PROCESS_IMAGE', $caseId, $sightingId, current_user_id()]);
                flash('success', 'Sighting submitted and queued for AI processing.');
            } else {
                $pdo->prepare('INSERT INTO ai_jobs (id, job_type, case_id, sighting_id, status, error_message, submitted_by) VALUES (?, ?, ?, ?, "FAILED", ?, ?)')
                    ->execute([uuid_v4(), $isVideo ? 'PROCESS_VIDEO' : 'PROCESS_IMAGE', $caseId, $sightingId, $err, current_user_id()]);
                flash('warning', 'Sighting stored, but the AI service rejected it: ' . $err);
            }
            redirect(url('sightings/detail.php?id=' . $sightingId));
        }
    }
}

// optional: allow choosing which registered camera produced the media
$cameras = $pdo->query('SELECT id, camera_code, name FROM camera_sources WHERE is_active = 1')->fetchAll();

page_header('Submit sighting', 'sightings');
?>
<div class="row justify-content-center">
  <div class="col-lg-8">
    <div class="card shadow-sm">
      <div class="card-header fw-semibold">Submit a sighting</div>
      <div class="card-body">
        <div class="alert alert-warning small">
          <strong>Consent and authorization:</strong> I confirm this media was obtained lawfully,
          the people appearing were informed (or capture was authorized in that location), and I
          authorize its processing by the AI pipeline for the selected case only. The media is
          stored in the private portal storage, never in the database, and never published.
        </div>
        <form method="post" enctype="multipart/form-data">
          <?= csrf_field() ?>
          <div class="row g-3">
            <div class="col-md-6">
              <label class="form-label">Case *</label>
              <select class="form-select" name="case_id" required>
                <?php foreach ($cases as $c): ?>
                  <option value="<?= (int)$c['id'] ?>" <?= $preselect === (int)$c['id'] ? 'selected' : '' ?>>
                    <?= e($c['case_code']) ?> - <?= e($c['person_full_name']) ?>
                  </option>
                <?php endforeach; ?>
              </select>
            </div>
            <div class="col-md-6">
              <label class="form-label">Camera source (optional)</label>
              <select class="form-select" name="camera_id">
                <option value="">Not camera-based</option>
                <?php foreach ($cameras as $c): ?>
                  <option value="<?= e($c['id']) ?>"><?= e($c['camera_code']) ?> - <?= e($c['name']) ?></option>
                <?php endforeach; ?>
              </select>
            </div>
            <div class="col-md-6">
              <label class="form-label">Location</label>
              <input class="form-control" name="location_label" placeholder="e.g. Bus stand road">
            </div>
            <div class="col-md-3">
              <label class="form-label">Latitude</label>
              <input class="form-control" name="lat" placeholder="28.6139">
            </div>
            <div class="col-md-3">
              <label class="form-label">Longitude</label>
              <input class="form-control" name="lng" placeholder="77.2090">
            </div>
            <div class="col-md-6">
              <label class="form-label">Occurred at</label>
              <input class="form-control" type="datetime-local" name="occurred_at">
            </div>
            <div class="col-md-6">
              <label class="form-label">Media * (photo <?= e(env_int('MAX_IMAGE_MB', 15)) ?> MB / video <?= e(env_int('MAX_VIDEO_MB', 200)) ?> MB max; video &lt;= <?= e(env_int('MAX_VIDEO_SECONDS', 120)) ?>s)</label>
              <input class="form-control" type="file" name="media" accept="image/jpeg,image/png,image/webp,video/mp4,video/webm,video/quicktime" required>
            </div>
            <div class="col-12">
              <label class="form-label">Notes</label>
              <textarea class="form-control" name="notes" rows="2"></textarea>
            </div>
            <div class="col-12">
              <div class="form-check">
                <input class="form-check-input" type="checkbox" name="consent" id="consent" required>
                <label class="form-check-label small" for="consent">I accept the consent statement above.</label>
              </div>
            </div>
            <div class="col-12">
              <button class="btn btn-primary">Upload and process</button>
              <a class="btn btn-outline-secondary" href="<?= url('sightings/index.php') ?>">Cancel</a>
            </div>
          </div>
        </form>
      </div>
    </div>
  </div>
</div>
<?php page_footer(); ?>
