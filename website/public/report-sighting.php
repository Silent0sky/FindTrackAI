<?php
/**
 * FindTrack AI - PUBLIC sighting submission (no account needed).
 *
 * Anti-spam / abuse controls:
 *  - session math CAPTCHA
 *  - per-IP rate limit (MAX_PUBLIC_SIGHTINGS_PER_HOUR, default 5)
 *  - strict file validation via store_private_upload (MIME sniffing, size caps)
 *  - consent record before AI processing
 *
 * Every submission enters as PENDING_REVIEW with a public reference code.
 * Nothing is published automatically; a human reviews each report.
 */
require_once __DIR__ . '/../config/bootstrap.php';

if (!db_schema_ready()) {
    page_header('Report a sighting', 'public-report', true);
    echo '<div class="alert alert-secondary">The portal is being set up. Please check back later.</div>';
    page_footer();
    exit;
}
db_ensure_public_columns();

$pdo   = db();
$maxPerHour = env_int('MAX_PUBLIC_SIGHTINGS_PER_HOUR', 5);
$ip   = client_ip();
$preselect = (int)($_GET['case'] ?? 0);
$submittedRef = '';

// Selectable cases: public + still actively searched
$caseStmt = $pdo->prepare(
    "SELECT id, case_code, person_full_name FROM missing_person_cases
     WHERE is_public = 1 AND status IN ('PENDING_APPROVAL','ACTIVE_MISSING','SIGHTING_RECEIVED','UNDER_REVIEW','PENDING_VERIFICATION')
     ORDER BY case_code LIMIT 200"
);
$caseStmt->execute();
$publicCases = $caseStmt->fetchAll();

// Simple per-IP rate limit on public submissions (portable time comparison)
$rateStmt = $pdo->prepare(
    "SELECT COUNT(*) FROM sightings
     WHERE source_type = 'PUBLIC_WEB' AND reporter_ip = ? AND created_at > ?"
);
$rateStmt->execute([$ip, date('Y-m-d H:i:s', strtotime('-1 hour'))]);
$rateLeft = max(0, $maxPerHour - (int)$rateStmt->fetchColumn());

// Math captcha (session-bound; validated on POST).
// IMPORTANT: generate the question only for a fresh (GET) render - it must
// still be the question the visitor actually saw when the POST is validated.
// The POST branch below consumes the answer first and then rotates the question.
function captcha_question(): void
{
    $a = random_int(2, 9);
    $b = random_int(1, 9);
    $_SESSION['captcha_sum'] = $a + $b;
    $_SESSION['captcha_q'] = "{$a} + {$b}";
}
if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
    captcha_question();
}

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $caseId      = (int)($_POST['case_id'] ?? 0);
    $loc         = trim($_POST['location_label'] ?? '');
    $occurred    = trim($_POST['occurred_at'] ?? '');
    $desc        = trim($_POST['description'] ?? '');
    $repName     = trim($_POST['reporter_name'] ?? '');
    $repContact  = trim($_POST['reporter_contact'] ?? '');
    $captcha     = trim($_POST['captcha'] ?? '');
    $expected    = (string)($_SESSION['captcha_sum'] ?? '');

    // CAPTCHA check (always consume the old question)
    $captchaOk = $expected !== '' && $captcha !== '' && hash_equals($expected, (string)preg_replace('/\D/', '', $captcha));
    captcha_question();

    if ($rateLeft <= 0) {
        flash('danger', 'Submission limit reached for this hour. Please try again later.');
    } elseif (!isset($_POST['consent'])) {
        flash('danger', 'You must accept the data-processing consent before submitting.');
    } elseif (!$captchaOk) {
        flash('danger', 'The anti-spam answer was wrong. Please try again.');
    } elseif (!$publicCases || !in_array($caseId, array_column($publicCases, 'id'), true)) {
        flash('danger', 'Select a valid missing-person case from the list.');
    } elseif ($desc === '' || mb_strlen($desc) < 5) {
        flash('danger', 'Please describe what you saw (at least 5 characters).');
    } elseif (!isset($_FILES['media']) || $_FILES['media']['error'] !== UPLOAD_ERR_OK) {
        flash('danger', 'Attach a photo of the sighting (a short video is also accepted).');
    } else {
        $isVideo = str_starts_with((string)($_FILES['media']['type'] ?? ''), 'video/');
        $kind = $isVideo ? 'video' : 'photo';
        // store_private_upload validates MIME type + size; uploaded_by stays NULL
        // for anonymous public reporters (media_files.uploaded_by FK -> users.id,
        // so a sentinel 0 would violate the constraint on MySQL)
        $media = store_private_upload('media', $kind, $caseId, null, (string)$_FILES['media']['name']);
        if ($media) {
            $ref = next_sighting_reference($pdo);
            $stmt = $pdo->prepare(
                'INSERT INTO sightings (case_id, reported_by, source_type, location_label, occurred_at, notes,
                                        status, reference_code, reporter_name, reporter_contact, reporter_ip, media_file_id)
                 VALUES (?, NULL, "PUBLIC_WEB", ?, ?, ?, "PENDING_REVIEW", ?, ?, ?, ?, ?)'
            );
            $stmt->execute([
                $caseId, $loc ?: null, $occurred ?: null, $desc,
                $ref, $repName ?: null, $repContact ?: null, $ip, $media['id'],
            ]);
            $sightingId = (int)$pdo->lastInsertId();

            $pdo->prepare(
                'INSERT INTO consent_records (user_id, consent_type, case_id, reference_text, ip_address)
                 VALUES (NULL, "SIGHTING_SUBMISSION", ?, ?, ?)'
            )->execute([$caseId, 'Public submission ' . $ref, $ip]);
            audit_log(null, 'PUBLIC_SIGHTING_SUBMITTED', 'sighting', $ref, ['case' => $caseId]);

            // Case moves into SIGHTING_RECEIVED while the report is under review
            $st = $pdo->prepare("SELECT status FROM missing_person_cases WHERE id = ?");
            $st->execute([$caseId]);
            if (($st->fetchColumn() ?: '') === 'ACTIVE_MISSING') {
                change_case_status($caseId, 'SIGHTING_RECEIVED', null, 'Public sighting ' . $ref . ' received');
            }

            // Best-effort AI queue (works only when the AI service is online)
            [$ok, $jobId, $err] = ai_submit_sighting($media, (string)$caseId, (string)$sightingId);
            if ($ok) {
                $pdo->prepare(
                    'INSERT INTO ai_jobs (id, job_type, case_id, sighting_id, status, submitted_by)
                     VALUES (?, ?, ?, ?, "QUEUED", NULL)'
                )->execute([$jobId, $isVideo ? 'PROCESS_VIDEO' : 'PROCESS_IMAGE', $caseId, $sightingId]);
            } else {
                $pdo->prepare(
                    'INSERT INTO ai_jobs (id, job_type, case_id, sighting_id, status, error_message, submitted_by)
                     VALUES (?, ?, ?, ?, "FAILED", ?, NULL)'
                )->execute([uuid_v4(), $isVideo ? 'PROCESS_VIDEO' : 'PROCESS_IMAGE', $caseId, $sightingId, $err]);
            }
            $submittedRef = $ref;
        }
    }
}

page_header('Report a sighting', 'public-report', true);
?>
<?php if ($submittedRef !== ''): ?>
<div class="row justify-content-center">
  <div class="col-lg-7">
    <div class="card shadow-sm border-success">
      <div class="card-body text-center py-5">
        <div class="fs-1">&#9989;</div>
        <h1 class="h4 fw-bold">Sighting received</h1>
        <p class="text-secondary">Your report was stored securely and is now
          <strong>pending human review</strong>. AI processing may highlight candidate
          matches, but only an authorized investigation officer can confirm an identity.</p>
        <div class="alert alert-success d-inline-block">
          Your reference number:
          <span class="fs-4 fw-bold font-monospace"><?= e($submittedRef) ?></span>
        </div>
        <div class="small text-secondary">Keep this number if you want to ask about your report.
          It contains no personal information.</div>
        <div class="mt-4 d-flex gap-2 justify-content-center flex-wrap">
          <a class="btn btn-primary" href="<?= url('public/missing-persons.php') ?>">Back to the directory</a>
          <a class="btn btn-outline-secondary" href="<?= url('public/report-sighting.php') ?>">Submit another sighting</a>
        </div>
      </div>
    </div>
  </div>
</div>
<?php else: ?>
<div class="row justify-content-center">
  <div class="col-lg-8">
    <?php if ($rateLeft <= 2): ?>
      <div class="alert alert-warning small">You have <?= max(0, $rateLeft) ?> submission(s) left this hour from your network.</div>
    <?php endif; ?>

    <div class="card shadow-sm">
      <div class="card-header fw-semibold">Report a sighting of a missing person</div>
      <div class="card-body">
        <div class="alert alert-info small">
          <strong>What happens after you submit?</strong> Your photo and description are stored
          privately, compared against case reference images by the AI pipeline, and reviewed by an
          authorized human investigator. Your contact details (optional) are visible to the
          investigation team only - never published. Every candidate match remains
          <strong>pending human verification</strong> until confirmed.
        </div>
        <form method="post" enctype="multipart/form-data">
          <?= csrf_field() ?>
          <div class="row g-3">
            <div class="col-md-8">
              <label class="form-label">Missing person case *</label>
              <?php if (!$publicCases): ?>
                <div class="alert alert-secondary small mb-0">No published cases are currently accepting sighting reports.</div>
              <?php else: ?>
              <select class="form-select" name="case_id" required>
                <option value="">Select a case&hellip;</option>
                <?php foreach ($publicCases as $c): ?>
                  <option value="<?= (int)$c['id'] ?>" <?= $preselect === (int)$c['id'] ? 'selected' : '' ?>>
                    <?= e($c['case_code']) ?> - <?= e($c['person_full_name']) ?>
                  </option>
                <?php endforeach; ?>
              </select>
              <?php endif; ?>
            </div>
            <div class="col-md-4">
              <label class="form-label">City / locality *</label>
              <input class="form-control" name="location_label" maxlength="120" placeholder="e.g. Sector 21 market" required>
            </div>
            <div class="col-md-6">
              <label class="form-label">Date of sighting *</label>
              <input class="form-control" type="date" name="occurred_date" id="occurredDate" required>
            </div>
            <div class="col-md-6">
              <label class="form-label">Approximate time</label>
              <input class="form-control" type="time" name="occurred_time" id="occurredTime">
            </div>
            <div class="col-12">
              <label class="form-label">What did you see? *</label>
              <textarea class="form-control" name="description" rows="3" maxlength="1500"
                        placeholder="Describe the person, clothing, direction of travel, who was with them&hellip;" required></textarea>
            </div>
            <div class="col-md-8">
              <label class="form-label">Sighting photo * (JPG/PNG/WebP, <?= e(env_int('MAX_IMAGE_MB', 15)) ?> MB; or MP4/WebM video up to <?= e(env_int('MAX_VIDEO_MB', 200)) ?> MB)</label>
              <input class="form-control" type="file" name="media" accept="image/jpeg,image/png,image/webp,video/mp4,video/webm,video/quicktime" required>
            </div>
            <div class="col-md-4">
              <label class="form-label">Anti-spam check *</label>
              <div class="input-group">
                <span class="input-group-text" id="captchaQ"><?= e($_SESSION['captcha_q']) ?> =</span>
                <input class="form-control" name="captcha" inputmode="numeric" required>
              </div>
            </div>
            <div class="col-md-6">
              <label class="form-label">Your name (optional)</label>
              <input class="form-control" name="reporter_name" maxlength="120">
            </div>
            <div class="col-md-6">
              <label class="form-label">Contact phone / email (optional)</label>
              <input class="form-control" name="reporter_contact" maxlength="160">
              <div class="form-text">Shown to the investigation team only - never published.</div>
            </div>
            <div class="col-12">
              <div class="form-check">
                <input class="form-check-input" type="checkbox" name="consent" id="consent" required>
                <label class="form-check-label small" for="consent">
                  I confirm this media was obtained lawfully and I authorize its processing by the
                  FindTrack AI pipeline for the selected case. I understand the AI produces
                  similarity candidates only and a human investigator makes every verification decision.
                </label>
              </div>
            </div>
            <div class="col-12 d-flex gap-2">
              <button class="btn btn-primary" <?= !$publicCases ? 'disabled' : '' ?>>Submit sighting</button>
              <a class="btn btn-outline-secondary" href="<?= url('public/missing-persons.php') ?>">Cancel</a>
            </div>
          </div>
        </form>
      </div>
    </div>
  </div>
</div>
<script>
// Combine date + approximate time into occurred_at (datetime-local) transparently
document.querySelector('form')?.addEventListener('submit', function () {
  const d = document.getElementById('occurredDate')?.value || '';
  const t = document.getElementById('occurredTime')?.value || '12:00';
  const hidden = document.createElement('input');
  hidden.type = 'hidden';
  hidden.name = 'occurred_at';
  hidden.value = d ? d + 'T' + t : '';
  this.appendChild(hidden);
});
</script>
<?php endif; ?>
<?php page_footer(); ?>
