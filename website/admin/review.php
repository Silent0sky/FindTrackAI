<?php
/**
 * FindTrack AI - AI processing dashboard and candidate verification.
 * This is where PENDING HUMAN VERIFICATION candidates become VERIFIED/REJECTED.
 * The AI alone NEVER verifies a person - only a human does, here.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN, ROLE_INVESTIGATION);

$pdo = db();

if ($_SERVER['REQUEST_METHOD'] === 'POST' && ($_POST['action'] ?? '') === 'decide') {
    $candidateId = (int)($_POST['candidate_id'] ?? 0);
    $decision = ($_POST['decision'] ?? '') === 'VERIFIED' ? 'VERIFIED' : 'REJECTED';
    $reason = trim($_POST['reason'] ?? '');

    $stmt = $pdo->prepare('SELECT * FROM ai_match_candidates WHERE id = ? LIMIT 1');
    $stmt->execute([$candidateId]);
    $cand = $stmt->fetch();
    if ($cand && $cand['review_status'] === 'PENDING_REVIEW') {
        try {
            $pdo->beginTransaction();
            $pdo->prepare('INSERT INTO review_decisions (candidate_id, reviewer_id, decision, reason) VALUES (?, ?, ?, ?)')
                ->execute([$candidateId, current_user_id(), $decision, $reason ?: null]);
            $pdo->prepare('UPDATE ai_match_candidates SET review_status = ? WHERE id = ?')
                ->execute([$decision, $candidateId]);

            $caseStmt = $pdo->prepare('SELECT c.*, s.id AS sighting_id, s.location_label, s.occurred_at, s.source_type
                                       FROM ai_match_candidates m
                                       JOIN missing_person_cases c ON c.id = m.case_id
                                       LEFT JOIN sightings s ON s.id = m.sighting_id
                                       WHERE m.id = ?');
            $caseStmt->execute([$candidateId]);
            $info = $caseStmt->fetch();

            if ($info) {
                if ($decision === 'VERIFIED') {
                    if ($info['sighting_id']) {
                        $pdo->prepare("UPDATE sightings SET status = 'VERIFIED' WHERE id = ?")->execute([$info['sighting_id']]);
                    }
                    change_case_status((int)$info['id'], 'VERIFIED_FOUND', current_user_id(), 'Candidate #' . $candidateId . ' verified by human review');
                } elseif ($info['sighting_id']) {
                    // only mark the sighting rejected when no other candidate stays open/verified
                    $left = $pdo->prepare("SELECT COUNT(*) AS c FROM ai_match_candidates
                                           WHERE sighting_id = ? AND review_status IN ('PENDING_REVIEW','VERIFIED')");
                    $left->execute([$info['sighting_id']]);
                    if ((int)$left->fetch()['c'] === 0) {
                        $pdo->prepare("UPDATE sightings SET status = 'REJECTED' WHERE id = ?")->execute([$info['sighting_id']]);
                    }
                }

                // Notification payload (spec section 9)
                $payload = [
                    'case_code'        => $info['case_code'],
                    'person_name'      => $info['person_full_name'],
                    'person_age'       => $info['person_age'],
                    'similarity_percent' => round((float)$cand['similarity'] * 100, 1),
                    'sighting_location' => $info['location_label'] ?? 'not provided',
                    'sighting_time'    => $info['occurred_at'] ?? null,
                    'source_type'      => $info['source_type'] ?? '',
                    'verification_status' => $decision === 'VERIFIED' ? 'VERIFIED (human review)' : 'REJECTED (human review)',
                    'portal_url'       => env('APP_URL', 'http://localhost') . '/family/index.php',
                ];
                $subject = ($decision === 'VERIFIED' ? 'Verified sighting - ' : 'Candidate rejected - ') . $info['case_code'];

                $recipients = $pdo->prepare(
                    "SELECT f.user_id, t.id AS tg_id FROM family_case_links f
                     LEFT JOIN telegram_accounts t ON t.user_id = f.user_id AND t.is_active = 1
                     WHERE f.case_id = ? AND f.is_authorized_for_notifications = 1"
                );
                $recipients->execute([$info['id']]);
                foreach ($recipients->fetchAll() as $r) {
                    enqueue_notification((int)$r['user_id'], $r['tg_id'] ? (int)$r['tg_id'] : null, 'CANDIDATE_VERIFIED', $subject, $payload);
                }
                if ($info['assigned_officer']) {
                    $ot = $pdo->prepare('SELECT id FROM telegram_accounts WHERE user_id = ? AND is_active = 1 LIMIT 1');
                    $ot->execute([$info['assigned_officer']]);
                    $tg = $ot->fetch();
                    enqueue_notification((int)$info['assigned_officer'], $tg ? (int)$tg['id'] : null, 'CANDIDATE_VERIFIED', $subject, $payload);
                }
            }
            $pdo->commit();
            audit_log(current_user_id(), 'REVIEW_DECISION', 'candidate', (string)$candidateId, ['decision' => $decision]);
            flash('success', 'Candidate #' . $candidateId . ' marked ' . $decision . '.');
        } catch (Throwable $e) {
            if ($pdo->inTransaction()) {
                $pdo->rollBack();
            }
            flash('danger', 'Decision failed: ' . $e->getMessage());
        }
    } else {
        flash('warning', 'Candidate not found or already decided.');
    }
    redirect(url('admin/review.php'));
}

$pending = $pdo->query(
    "SELECT m.*, c.case_code, c.person_full_name, c.person_age, c.similarity AS sim_dup,
            ref.file_uuid AS ref_uuid, ref.id AS ref_id,
            crop.id AS crop_id,
            s.location_label, s.occurred_at, s.source_type, u.full_name AS reviewer
     FROM ai_match_candidates m
     JOIN missing_person_cases c ON c.id = m.case_id
     LEFT JOIN media_files ref ON ref.id = m.reference_media_id
     LEFT JOIN media_files crop ON crop.id = m.crop_media_id
     LEFT JOIN sightings s ON s.id = m.sighting_id
     WHERE m.review_status = 'PENDING_REVIEW'
     ORDER BY m.similarity DESC LIMIT 60"
)->fetchAll();

$jobs = $pdo->query(
    "SELECT j.*, c.case_code, u.full_name AS submitter
     FROM ai_jobs j
     LEFT JOIN missing_person_cases c ON c.id = j.case_id
     LEFT JOIN users u ON u.id = j.submitted_by
     ORDER BY j.created_at DESC LIMIT 25"
)->fetchAll();

page_header('AI review', 'admin-review');
?>
<div class="d-flex justify-content-between align-items-center mb-3">
  <h1 class="h3 fw-bold mb-0">AI processing &amp; candidate review</h1>
  <form method="get"><button class="btn btn-outline-secondary btn-sm">Refresh now</button></form>
</div>

<div class="alert alert-info small">
  Every candidate below was produced by the AI pipeline and is
  <strong>PENDING HUMAN VERIFICATION</strong>. Similarity is a visual similarity measure,
  <strong>not</strong> an identity probability. Verify only after comparing the candidate
  crop with the case reference photos.
</div>

<div class="card shadow-sm mb-4">
  <div class="card-header fw-semibold">Pending candidates (<?= count($pending) ?>)</div>
  <div class="card-body">
    <?php if (!$pending): ?>
      <p class="text-secondary mb-0">No candidates awaiting review.</p>
    <?php endif; ?>
    <div class="row g-3">
      <?php foreach ($pending as $p): ?>
        <div class="col-md-6 col-xl-4">
          <div class="card h-100 <?= ((int)$p['is_above_threshold']) ? 'border-primary' : '' ?>">
            <div class="card-body">
              <div class="d-flex justify-content-between mb-2">
                <span class="fw-semibold"><?= e($p['case_code']) ?></span>
                <?= status_badge($p['review_status']) ?>
              </div>
              <div class="row g-2 mb-2">
                <div class="col-6">
                  <div class="small text-secondary">Candidate crop</div>
                  <?php if ($p['crop_id']): ?>
                    <img class="img-thumbnail w-100" style="max-height:180px" src="<?= url('media.php?f=' . (int)$p['crop_id']) ?>" alt="candidate crop">
                  <?php else: ?>
                    <div class="text-danger small">Crop missing</div>
                  <?php endif; ?>
                </div>
                <div class="col-6">
                  <div class="small text-secondary">Reference photo</div>
                  <?php if ($p['ref_id']): ?>
                    <img class="img-thumbnail w-100" style="max-height:180px" src="<?= url('media.php?f=' . (int)$p['ref_id']) ?>" alt="reference">
                  <?php else: ?>
                    <div class="text-danger small">Reference missing</div>
                  <?php endif; ?>
                </div>
              </div>
              <ul class="list-unstyled small mb-2">
                <li><strong>Person:</strong> <?= e($p['person_full_name']) ?> (<?= e((string)$p['person_age']) ?>)</li>
                <li><strong>Similarity:</strong> <?= format_similarity($p['similarity']) ?>
                  <?= ((int)$p['is_above_threshold']) ? '<span class="badge bg-primary">above threshold</span>' : '<span class="badge bg-secondary">below threshold</span>' ?></li>
                <?php if ($p['frame_ts_seconds'] !== null && (float)$p['frame_ts_seconds'] > 0): ?>
                  <li><strong>Frame at:</strong> <?= e((string)$p['frame_ts_seconds']) ?>s</li>
                <?php endif; ?>
                <?php if ($p['location_label']): ?>
                  <li><strong>Sighting:</strong> <?= e($p['location_label']) ?> (<?= e($p['occurred_at'] ?? '') ?>)</li>
                  <li><strong>Source:</strong> <?= e(str_replace('_', ' ', (string)$p['source_type'])) ?></li>
                <?php endif; ?>
              </ul>
              <form method="post" class="row g-1 align-items-center">
                <?= csrf_field() ?>
                <input type="hidden" name="action" value="decide">
                <input type="hidden" name="candidate_id" value="<?= (int)$p['id'] ?>">
                <input class="form-control form-control-sm" name="reason" placeholder="Reason / notes (optional)">
                <div class="col-auto mt-1">
                  <button class="btn btn-sm btn-success" name="decision" value="VERIFIED">Verify</button>
                  <button class="btn btn-sm btn-danger" name="decision" value="REJECTED">Reject</button>
                </div>
              </form>
            </div>
          </div>
        </div>
      <?php endforeach; ?>
    </div>
  </div>
</div>

<div class="card shadow-sm">
  <div class="card-header fw-semibold">Recent AI jobs (<?= count($jobs) ?>) - statuses refresh when a sighting detail page is open</div>
  <div class="table-responsive">
    <table class="table table-sm mb-0 align-middle">
      <thead><tr><th>Job ID</th><th>Case</th><th>Type</th><th>Status</th><th>Progress</th><th>Submitted</th><th>Error</th></tr></thead>
      <tbody>
      <?php if (!$jobs): ?>
        <tr><td colspan="7" class="text-center text-secondary py-3">No jobs yet.</td></tr>
      <?php endif; ?>
      <?php foreach ($jobs as $j): ?>
        <tr>
          <td class="font-monospace small"><?= e(substr($j['id'], 0, 12)) ?>&hellip;</td>
          <td><?= e($j['case_code'] ?? '-') ?></td>
          <td class="small"><?= e(str_replace('_', ' ', $j['job_type'])) ?></td>
          <td><?= status_badge($j['status']) ?></td>
          <td class="small"><?= e($j['progress_message'] ?? '') ?></td>
          <td class="small text-secondary"><?= e($j['submitter'] ?? '') ?><br><?= e($j['created_at']) ?></td>
          <td class="small text-danger"><?= e(mb_strimwidth((string)($j['error_message'] ?? ''), 0, 120, '...')) ?></td>
        </tr>
      <?php endforeach; ?>
      </tbody>
    </table>
  </div>
</div>
<?php page_footer(); ?>
