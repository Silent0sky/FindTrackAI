<?php
/**
 * FindTrack AI - investigation case review: case info, sightings, candidates,
 * review decisions and timeline for the assigned officer (or admin).
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN, ROLE_INVESTIGATION);

$caseId = (int)($_GET['id'] ?? 0);
if (!can_access_case($caseId, $case)) {
    http_response_code(404);
    exit('Case not found');
}
$pdo = db();

// Reuse the admin decision logic by including the same handler inline
if ($_SERVER['REQUEST_METHOD'] === 'POST' && ($_POST['action'] ?? '') === 'decide') {
    $candidateId = (int)($_POST['candidate_id'] ?? 0);
    $decision = ($_POST['decision'] ?? '') === 'VERIFIED' ? 'VERIFIED' : 'REJECTED';
    $reason = trim($_POST['reason'] ?? '');
    $recovery = trim($_POST['recovery_details'] ?? '');
    $stmt = $pdo->prepare('SELECT * FROM ai_match_candidates WHERE id = ? LIMIT 1');
    $stmt->execute([$candidateId]);
    $cand = $stmt->fetch();
    if ($cand && (int)$cand['case_id'] === $caseId && $cand['review_status'] === 'PENDING_REVIEW') {
        try {
            $pdo->beginTransaction();
            $pdo->prepare('INSERT INTO review_decisions (candidate_id, reviewer_id, decision, reason) VALUES (?, ?, ?, ?)')
                ->execute([$candidateId, current_user_id(), $decision, $reason ?: null]);
            $pdo->prepare('UPDATE ai_match_candidates SET review_status = ? WHERE id = ?')->execute([$decision, $candidateId]);

            $info = $pdo->query(
                "SELECT * FROM missing_person_cases WHERE id = " . (int)$cand['case_id'] . " LIMIT 1"
            )->fetch();
            $sight = null;
            if ($cand['sighting_id']) {
                $sg = $pdo->prepare('SELECT * FROM sightings WHERE id = ?');
                $sg->execute([$cand['sighting_id']]);
                $sight = $sg->fetch();
            }

            if ($decision === 'VERIFIED') {
                if ($cand['sighting_id']) {
                    $pdo->prepare("UPDATE sightings SET status = 'VERIFIED' WHERE id = ?")->execute([$cand['sighting_id']]);
                }
                // Human verification complete -> the case becomes VERIFIED_FOUND.
                // Recovery details are stored in the status history note.
                change_case_status(
                    (int)$cand['case_id'], 'VERIFIED_FOUND', current_user_id(),
                    'Candidate #' . $candidateId . ' verified by human review'
                    . ($recovery !== '' ? ' | Recovery details: ' . $recovery : '')
                );
            } elseif ($cand['sighting_id']) {
                $left = $pdo->prepare("SELECT COUNT(*) c FROM ai_match_candidates WHERE sighting_id = ? AND review_status IN ('PENDING_REVIEW','VERIFIED')");
                $left->execute([$cand['sighting_id']]);
                if ((int)$left->fetch()['c'] === 0) {
                    $pdo->prepare("UPDATE sightings SET status = 'REJECTED' WHERE id = ?")->execute([$cand['sighting_id']]);
                }
            }

            $payload = [
                'case_code'          => $info['case_code'],
                'person_name'        => $info['person_full_name'],
                'person_age'         => $info['person_age'],
                'similarity_percent' => round((float)$cand['similarity'] * 100, 1),
                'sighting_location'  => $sight['location_label'] ?? 'not provided',
                'sighting_time'      => $sight['occurred_at'] ?? null,
                'source_type'        => $sight['source_type'] ?? '',
                'verification_status'=> $decision === 'VERIFIED' ? 'VERIFIED (human review)' : 'REJECTED (human review)',
                'recovery_details'   => $recovery,
                'portal_url'         => env('APP_URL', 'http://localhost') . '/family/index.php',
            ];
            $subject = ($decision === 'VERIFIED' ? 'Verified sighting - ' : 'Candidate rejected - ') . $info['case_code'];
            $recipients = $pdo->prepare(
                "SELECT f.user_id, t.id AS tg_id FROM family_case_links f
                 LEFT JOIN telegram_accounts t ON t.user_id = f.user_id AND t.is_active = 1
                 WHERE f.case_id = ? AND f.is_authorized_for_notifications = 1"
            );
            $recipients->execute([$cand['case_id']]);
            foreach ($recipients->fetchAll() as $r) {
                enqueue_notification((int)$r['user_id'], $r['tg_id'] ? (int)$r['tg_id'] : null, 'CANDIDATE_VERIFIED', $subject, $payload);
            }
            $pdo->commit();
            audit_log(current_user_id(), 'REVIEW_DECISION', 'candidate', (string)$candidateId, ['decision' => $decision]);
            flash('success', 'Candidate #' . $candidateId . ' marked ' . $decision . ' and family notified (if authorized + linked).');

            // Optional: publish the recovery announcement to the public channel
            if ($decision === 'VERIFIED' && isset($_POST['publish_found_alert'])) {
                if (!tg_configured()) {
                    flash('warning', 'FOUND_ALERT was NOT queued: bot token is not configured.');
                } elseif (!tg_channel_enabled()) {
                    flash('warning', 'FOUND_ALERT was NOT queued: public announcements are disabled.');
                } else {
                    queue_publication($caseId, 'FOUND_ALERT', build_found_alert_caption($info), public_case_photo_id($caseId));
                    audit_log(current_user_id(), 'TELEGRAM_PUBLISH_QUEUED', 'case', (string)$caseId, ['type' => 'FOUND_ALERT']);
                    flash('success', 'FOUND_ALERT queued for the public Telegram channel.');
                }
            }
        } catch (Throwable $e) {
            if ($pdo->inTransaction()) {
                $pdo->rollBack();
            }
            flash('danger', 'Decision failed: ' . $e->getMessage());
        }
    } else {
        flash('warning', 'Candidate not found, not in this case, or already decided.');
    }
    redirect(url('investigation/case_review.php?id=' . $caseId));
}

$refs = $pdo->prepare('SELECT * FROM media_files WHERE case_id = ? AND kind = "CASE_REFERENCE" ORDER BY created_at DESC');
$refs->execute([$caseId]);
$references = $refs->fetchAll();

$sightings = $pdo->prepare('SELECT * FROM sightings WHERE case_id = ? ORDER BY created_at DESC LIMIT 50');
$sightings->execute([$caseId]);
$sightList = $sightings->fetchAll();

$candidates = $pdo->prepare(
    'SELECT m.*, ref.id AS ref_id, crop.id AS crop_id, s.location_label, s.occurred_at
     FROM ai_match_candidates m
     LEFT JOIN media_files ref ON ref.id = m.reference_media_id
     LEFT JOIN media_files crop ON crop.id = m.crop_media_id
     LEFT JOIN sightings s ON s.id = m.sighting_id
     WHERE m.case_id = ?
     ORDER BY FIELD(m.review_status, "PENDING_REVIEW", "VERIFIED", "REJECTED"), m.similarity DESC LIMIT 60'
);
$candidates->execute([$caseId]);
$candidateList = $candidates->fetchAll();

$history = $pdo->prepare(
    'SELECT h.*, u.full_name FROM case_status_history h LEFT JOIN users u ON u.id = h.changed_by
     WHERE h.case_id = ? ORDER BY h.changed_at DESC LIMIT 50'
);
$history->execute([$caseId]);
$historyList = $history->fetchAll();

page_header('Review ' . $case['case_code'], 'investigation');
?>
<div class="d-flex flex-wrap justify-content-between align-items-center mb-3 gap-2">
  <div>
    <h1 class="h3 fw-bold mb-0"><?= e($case['person_full_name']) ?> <span class="font-monospace fs-6 text-secondary"><?= e($case['case_code']) ?></span></h1>
    <?= status_badge($case['status']) ?>
  </div>
  <div class="d-flex gap-2">
    <a class="btn btn-outline-secondary" href="<?= url('investigation/index.php') ?>">Back</a>
    <a class="btn btn-outline-primary" href="<?= url('sightings/upload.php?case=' . $caseId) ?>">Add sighting</a>
  </div>
</div>

<div class="row g-4">
  <div class="col-lg-4">
    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Case reference photos</div>
      <div class="card-body">
        <div class="row g-2">
          <?php if (!$references): ?><p class="text-secondary small mb-0">No reference photos indexed.</p><?php endif; ?>
          <?php foreach ($references as $r): ?>
            <div class="col-6"><img class="img-thumbnail w-100" src="<?= url('media.php?f=' . (int)$r['id']) ?>" alt="reference"></div>
          <?php endforeach; ?>
        </div>
      </div>
    </div>
    <div class="card shadow-sm">
      <div class="card-header fw-semibold">Case timeline</div>
      <ul class="list-group list-group-flush">
        <?php foreach ($historyList as $h): ?>
          <li class="list-group-item small">
            <strong><?= e($h['changed_at']) ?></strong> <?= e($h['old_status'] ?? '(new)') ?> &rarr; <?= status_badge($h['new_status']) ?>
            <?php if ($h['note']): ?><div class="text-secondary"><?= e($h['note']) ?></div><?php endif; ?>
          </li>
        <?php endforeach; ?>
      </ul>
    </div>
  </div>

  <div class="col-lg-8">
    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">AI candidates - PENDING HUMAN VERIFICATION first</div>
      <div class="card-body">
        <?php if (!$candidateList): ?>
          <p class="text-secondary mb-0">No AI candidates yet. Process a sighting photo/video to generate candidates.</p>
        <?php endif; ?>
        <div class="row g-3">
          <?php foreach ($candidateList as $p): ?>
            <div class="col-md-6">
              <div class="card h-100 <?= $p['review_status'] === 'PENDING_REVIEW' ? 'border-warning' : ($p['review_status'] === 'VERIFIED' ? 'border-success' : 'border-danger') ?>">
                <div class="card-body">
                  <div class="d-flex justify-content-between mb-2">
                    <span class="small">Job <span class="font-monospace"><?= e(substr($p['job_id'], 0, 8)) ?></span></span>
                    <?= status_badge($p['review_status']) ?>
                  </div>
                  <div class="row g-2 mb-2">
                    <div class="col-6">
                      <?php if ($p['crop_id']): ?>
                        <img class="img-thumbnail w-100" style="max-height:160px" src="<?= url('media.php?f=' . (int)$p['crop_id']) ?>" alt="candidate">
                      <?php endif; ?>
                    </div>
                    <div class="col-6">
                      <?php if ($p['ref_id']): ?>
                        <img class="img-thumbnail w-100" style="max-height:160px" src="<?= url('media.php?f=' . (int)$p['ref_id']) ?>" alt="reference">
                      <?php endif; ?>
                    </div>
                  </div>
                  <div class="small mb-2">
                    <strong>Similarity:</strong> <?= format_similarity($p['similarity']) ?>
                    (visual similarity, not identity probability)<br>
                    <?php if ((float)$p['frame_ts_seconds'] > 0): ?><strong>Frame:</strong> <?= e((string)$p['frame_ts_seconds']) ?>s<br><?php endif; ?>
                    <?php if ($p['location_label']): ?><strong>Sighting:</strong> <?= e($p['location_label']) ?> (<?= e($p['occurred_at'] ?? '') ?>)<br><?php endif; ?>
                  </div>
                  <?php if ($p['review_status'] === 'PENDING_REVIEW'): ?>
                    <form method="post" class="row g-1 align-items-center">
                      <?= csrf_field() ?>
                      <input type="hidden" name="action" value="decide">
                      <input type="hidden" name="candidate_id" value="<?= (int)$p['id'] ?>">
                      <input class="form-control form-control-sm" name="reason" placeholder="Reason (optional)">
                      <input class="form-control form-control-sm mt-1" name="recovery_details"
                             placeholder="Recovery details (required for VERIFIED, stored in case history)">
                      <div class="form-check ms-1 mt-1">
                        <input class="form-check-input" type="checkbox" name="publish_found_alert" id="pf<?= (int)$p['id'] ?>">
                        <label class="form-check-label small" for="pf<?= (int)$p['id'] ?>">Also publish FOUND_ALERT to the public Telegram channel</label>
                      </div>
                      <div class="col-auto mt-1">
                        <button class="btn btn-sm btn-success" name="decision" value="VERIFIED">Verify</button>
                        <button class="btn btn-sm btn-danger" name="decision" value="REJECTED">Reject</button>
                      </div>
                    </form>
                  <?php endif; ?>
                </div>
              </div>
            </div>
          <?php endforeach; ?>
        </div>
      </div>
    </div>

    <div class="card shadow-sm">
      <div class="card-header fw-semibold">Sightings (<?= count($sightList) ?>)</div>
      <div class="table-responsive">
        <table class="table table-sm mb-0 align-middle">
          <thead><tr><th>#</th><th>Location</th><th>Occurred</th><th>Source</th><th>Status</th><th></th></tr></thead>
          <tbody>
          <?php foreach ($sightList as $s): ?>
            <tr>
              <td><?= (int)$s['id'] ?></td>
              <td><?= e($s['location_label'] ?? '-') ?></td>
              <td class="small"><?= e($s['occurred_at'] ?? $s['created_at']) ?></td>
              <td class="small"><?= e(str_replace('_', ' ', $s['source_type'])) ?></td>
              <td><?= status_badge($s['status']) ?></td>
              <td><a class="btn btn-sm btn-outline-primary" href="<?= url('sightings/detail.php?id=' . (int)$s['id']) ?>">Open</a></td>
            </tr>
          <?php endforeach; ?>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</div>
<?php page_footer(); ?>
