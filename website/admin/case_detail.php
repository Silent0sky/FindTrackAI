<?php
/**
 * FindTrack AI - admin case detail: references, family links, officer,
 * status changes, timeline, map and quick AI compare.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN);
db_ensure_public_columns(); // upgrade pre-wall databases before the case row is read

$caseId = (int)($_GET['id'] ?? 0);
if (!can_access_case($caseId, $case)) {
    http_response_code(404);
    exit('Case not found');
}
$pdo = db();

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $action = $_POST['action'] ?? '';
    if ($action === 'add_reference' && !empty($_FILES['photo']['name'])) {
        $media = store_private_upload('photo', 'reference', $caseId, current_user_id(), (string)$_FILES['photo']['name']);
        if ($media) {
            $res = ai_index_reference((string)$caseId, $media['uuid'], $media['abs_path']);
            if ($res['ok'] ?? false) {
                flash('success', 'Reference photo stored and indexed: ' . ($res['note'] ?? ''));
            } else {
                flash('danger', 'Indexed failed: ' . ($res['error'] ?? $res['detail'] ?? 'unknown') . '. Is the AI service running?');
            }
            audit_log(current_user_id(), 'REFERENCE_UPLOAD', 'case', (string)$caseId, ['media' => $media['uuid']]);
        }
    } elseif ($action === 'link_family') {
        $uid = (int)($_POST['user_id'] ?? 0);
        $rel = trim($_POST['relationship'] ?? 'RELATIVE');
        $auth = isset($_POST['authorize_notifications']) ? 1 : 0;
        if ($uid > 0) {
            try {
                $pdo->prepare('INSERT INTO family_case_links (case_id, user_id, relationship, is_authorized_for_notifications)
                               VALUES (?, ?, ?, ?) ON DUPLICATE KEY UPDATE relationship = VALUES(relationship), is_authorized_for_notifications = VALUES(is_authorized_for_notifications)')
                    ->execute([$caseId, $uid, $rel, $auth]);
                audit_log(current_user_id(), 'FAMILY_LINK', 'case', (string)$caseId, ['user' => $uid]);
                flash('success', 'Family member linked.');
            } catch (Throwable $e) {
                flash('danger', 'Link failed: ' . $e->getMessage());
            }
        }
    } elseif ($action === 'assign_officer') {
        $uid = (int)($_POST['officer_id'] ?? 0);
        if ($uid > 0) {
            $pdo->prepare('UPDATE missing_person_cases SET assigned_officer = ? WHERE id = ?')->execute([$uid, $caseId]);
            $pdo->prepare('INSERT INTO investigation_assignments (case_id, officer_id, assigned_by) VALUES (?, ?, ?)')
                ->execute([$caseId, $uid, current_user_id()]);
            audit_log(current_user_id(), 'OFFICER_ASSIGN', 'case', (string)$caseId, ['officer' => $uid]);
            flash('success', 'Investigation officer assigned.');
        }
    } elseif ($action === 'change_status') {
        $new = $_POST['new_status'] ?? '';
        if (in_array($new, CASE_STATUSES, true)) {
            change_case_status($caseId, $new, current_user_id(), trim($_POST['note'] ?? ''));
            flash('success', 'Status updated to ' . $new);
        }
    } elseif ($action === 'toggle_public_wall') {
        // Officer-controlled publication on the homepage "Found & Reunited" wall.
        // Only cases in a found state may be published; anything else is
        // force-unpublished so stale flags never leak to the public page.
        $publish = isset($_POST['publish_wall']) ? 1 : 0;
        $isFoundState = $case['status'] === FOUND_STATUS;
        if ($isFoundState) {
            $pdo->prepare(
                'UPDATE missing_person_cases SET is_public_success = ?, resolved_at = COALESCE(resolved_at, NOW()) WHERE id = ?'
            )->execute([$publish, $caseId]);
            audit_log(current_user_id(), 'PUBLIC_WALL_TOGGLE', 'case', (string)$caseId, ['published' => $publish]);
            flash('success', $publish
                ? 'Case published on the public "Found & Reunited" wall.'
                : 'Case removed from the public wall.');
        } else {
            $pdo->prepare(
                'UPDATE missing_person_cases SET is_public_success = 0, resolved_at = NULL WHERE id = ?'
            )->execute([$caseId]);
            flash('warning', 'Only cases marked "Verified found" can appear on the public wall.');
        }
    } elseif ($action === 'toggle_public_directory') {
        // Public "Missing Persons" directory approval (admin/officer controlled)
        $publish = isset($_POST['publish_public']) ? 1 : 0;
        if ($publish) {
            $fields = [];
            if (isset($_POST['pub_age'])) { $fields[] = 'AGE'; }
            if (isset($_POST['pub_gender'])) { $fields[] = 'GENDER'; }
            $pubDesc = trim($_POST['public_description'] ?? '');
            $pdo->prepare(
                'UPDATE missing_person_cases
                 SET is_public = 1, public_approved_by = ?, public_approved_at = NOW(),
                     public_fields = ?, public_description = ?
                 WHERE id = ?'
            )->execute([current_user_id(), implode(',', $fields), $pubDesc ?: null, $caseId]);
            audit_log(current_user_id(), 'PUBLIC_DIRECTORY_APPROVED', 'case', (string)$caseId, ['fields' => $fields]);
            flash('success', 'Case is now PUBLISHED on the public missing-persons directory.');
        } else {
            $pdo->prepare('UPDATE missing_person_cases SET is_public = 0 WHERE id = ?')->execute([$caseId]);
            audit_log(current_user_id(), 'PUBLIC_DIRECTORY_REVOKED', 'case', (string)$caseId, []);
            flash('success', 'Case removed from the public directory.');
        }
    } elseif ($action === 'toggle_photo_public') {
        // Approve a reference photo for publication (media + case must both be public)
        $mediaId = (int)($_POST['media_id'] ?? 0);
        $makePublic = isset($_POST['make_public']) ? 1 : 0;
        $m = $pdo->prepare('SELECT id FROM media_files WHERE id = ? AND case_id = ? AND kind = "CASE_REFERENCE"');
        $m->execute([$mediaId, $caseId]);
        if ($m->fetch()) {
            $pdo->prepare('UPDATE media_files SET is_public = ? WHERE id = ?')->execute([$makePublic, $mediaId]);
            audit_log(current_user_id(), 'MEDIA_PUBLIC_TOGGLE', 'media', (string)$mediaId, ['public' => $makePublic]);
            flash('success', $makePublic ? 'Photo approved for the public directory.' : 'Photo removed from public view.');
        }
    } elseif ($action === 'publish_telegram') {
        // Queue a public channel announcement (deduplicated by the DB unique key)
        $type = ($_POST['announcement_type'] ?? '') === 'FOUND_ALERT' ? 'FOUND_ALERT' : 'MISSING_ALERT';
        if ($type === 'FOUND_ALERT' && $case['status'] !== FOUND_STATUS) {
            flash('danger', 'FOUND_ALERT can only be published for cases marked VERIFIED FOUND.');
        } elseif ($type === 'MISSING_ALERT' && (int)$case['is_public'] !== 1) {
            flash('danger', 'Approve the case for the public directory before publishing a MISSING_ALERT.');
        } elseif (!tg_configured()) {
            flash('danger', 'Bot token is not configured - set it on the Telegram page or in config\\.env.');
        } elseif (!tg_channel_enabled()) {
            flash('warning', 'Public channel announcements are currently disabled (Telegram page).');
        } else {
            $photoId = public_case_photo_id($caseId);
            $caption = $type === 'FOUND_ALERT'
                ? build_found_alert_caption($case)
                : build_missing_alert_caption($case);
            queue_publication($caseId, $type, $caption, $photoId ?: null);
            audit_log(current_user_id(), 'TELEGRAM_PUBLISH_QUEUED', 'case', (string)$caseId, ['type' => $type]);
            flash('success', ucfirst(str_replace('_', ' ', $type))
                . ' queued - the Telegram bot publishes it within seconds (duplicates are prevented automatically).');
        }
    }
    redirect(url("admin/case_detail.php?id={$caseId}"));
}

$refs = $pdo->prepare('SELECT * FROM media_files WHERE case_id = ? AND kind = "CASE_REFERENCE" ORDER BY created_at DESC');
$refs->execute([$caseId]);
$references = $refs->fetchAll();

// Per-case Telegram publication log
$pubStmt = $pdo->prepare(
    'SELECT p.* FROM telegram_publications p
     WHERE p.case_id = ? ORDER BY p.created_at DESC LIMIT 10'
);
$pubStmt->execute([$caseId]);
$publications = $pubStmt->fetchAll();
$channelReady = tg_configured() && tg_channel_id() !== '';
$channelOn = tg_channel_enabled();

$sightings = $pdo->prepare(
    'SELECT s.*, m.id AS media_id FROM sightings s LEFT JOIN media_files m ON m.id = s.media_file_id
     WHERE s.case_id = ? ORDER BY s.created_at DESC LIMIT 50'
);
$sightings->execute([$caseId]);
$sightList = $sightings->fetchAll();

$history = $pdo->prepare(
    'SELECT h.*, u.full_name FROM case_status_history h LEFT JOIN users u ON u.id = h.changed_by
     WHERE h.case_id = ? ORDER BY h.changed_at DESC LIMIT 50'
);
$history->execute([$caseId]);
$historyList = $history->fetchAll();

$famLinks = $pdo->prepare(
    'SELECT f.*, u.full_name, u.username, (SELECT COUNT(*) FROM telegram_accounts t WHERE t.user_id = f.user_id AND t.is_active = 1) AS tg
     FROM family_case_links f JOIN users u ON u.id = f.user_id WHERE f.case_id = ?'
);
$famLinks->execute([$caseId]);
$family = $famLinks->fetchAll();

$officers = $pdo->query(
    "SELECT u.id, u.full_name FROM users u JOIN user_roles ur ON ur.user_id = u.id
     JOIN roles r ON r.id = ur.role_id WHERE r.name = 'INVESTIGATION_OFFICER' AND u.is_active = 1"
)->fetchAll();
$famUsers = $pdo->query(
    "SELECT u.id, u.full_name FROM users u JOIN user_roles ur ON ur.user_id = u.id
     JOIN roles r ON r.id = ur.role_id WHERE r.name = 'FAMILY_MEMBER' AND u.is_active = 1"
)->fetchAll();

$coords = null;
if ($case['last_seen_lat'] !== null && $case['last_seen_lng'] !== null) {
    $coords = [(float)$case['last_seen_lat'], (float)$case['last_seen_lng']];
}
page_header('Case ' . $case['case_code'], 'admin-cases');
?>
<div class="d-flex flex-wrap justify-content-between align-items-center mb-3 gap-2">
  <div>
    <h1 class="h3 fw-bold mb-0"><?= e($case['person_full_name']) ?> <span class="font-monospace fs-6 text-secondary"><?= e($case['case_code']) ?></span></h1>
    <div><?= status_badge($case['status']) ?>
      <?= (int)$case['is_public'] === 1 ? '<span class="badge bg-success">Public directory</span>' : '<span class="badge bg-secondary">Private</span>' ?>
      <span class="text-secondary small">Registered <?= e($case['created_at']) ?></span></div>
  </div>
  <div class="d-flex gap-2">
    <?php if ((int)$case['is_public'] === 1): ?>
      <a class="btn btn-outline-success btn-sm" href="<?= url('public/case.php?id=' . $caseId) ?>" target="_blank">View public page</a>
    <?php endif; ?>
    <a class="btn btn-outline-secondary" href="<?= url('admin/cases.php') ?>">Back to cases</a>
  </div>
</div>

<div class="row g-4">
  <div class="col-lg-4">
    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Person details</div>
      <ul class="list-group list-group-flush small">
        <li class="list-group-item"><strong>Age:</strong> <?= e((string)$case['person_age']) ?></li>
        <li class="list-group-item"><strong>Gender:</strong> <?= e($case['person_gender']) ?></li>
        <li class="list-group-item"><strong>Description:</strong> <?= nl2br(e($case['person_description'] ?? '-')) ?></li>
        <li class="list-group-item"><strong>Last seen:</strong> <?= e($case['last_seen_location'] ?? '-') ?> (<?= e($case['last_seen_datetime'] ?? '-') ?>)</li>
        <li class="list-group-item"><strong>Officer:</strong> <?= e($case['assigned_officer'] ? ($pdo->query('SELECT full_name FROM users WHERE id = ' . (int)$case['assigned_officer'])->fetch()['full_name'] ?? '-') : 'unassigned') ?></li>
      </ul>
    </div>

    <?php if ($coords): ?>
    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Last seen location</div>
      <div id="caseMap" style="height: 240px"></div>
    </div>
    <?php endif; ?>

    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Actions</div>
      <div class="card-body">
        <form method="post" class="mb-3">
          <?= csrf_field() ?><input type="hidden" name="action" value="change_status">
          <label class="form-label small">Change status</label>
          <div class="d-flex gap-2">
            <select class="form-select" name="new_status">
              <?php foreach (CASE_STATUSES as $s): ?>
                <option value="<?= $s ?>" <?= $case['status'] === $s ? 'selected' : '' ?>><?= e(str_replace('_', ' ', $s)) ?></option>
              <?php endforeach; ?>
            </select>
            <button class="btn btn-outline-primary">Apply</button>
          </div>
          <input class="form-control form-control-sm mt-2" name="note" placeholder="Note (optional)">
          <div class="form-text small">VERIFIED_FOUND should only be set after a human has verified a candidate match (AI Review).</div>
        </form>

        <?php $isFoundState = $case['status'] === FOUND_STATUS; ?>
        <form method="post" class="mb-3 border-top pt-3">
          <?= csrf_field() ?><input type="hidden" name="action" value="toggle_public_wall">
          <label class="form-label small fw-semibold">Public &quot;Found &amp; Reunited&quot; wall</label>
          <div class="form-check form-switch">
            <input class="form-check-input" type="checkbox" role="switch" name="publish_wall" id="pubwall"
                   <?= (int)($case['is_public_success'] ?? 0) === 1 ? 'checked' : '' ?> <?= $isFoundState ? '' : 'disabled' ?>>
            <label class="form-check-label small" for="pubwall">
              Show this person's name on the public homepage wall
            </label>
          </div>
          <div class="small text-secondary mt-1">
            <?= $isFoundState
                ? 'Publishes name, case code and resolution date. No photos or contact details are shown.'
                : 'Available once the status is "Verified found".' ?>
          </div>
          <?php if ($isFoundState): ?><button class="btn btn-sm btn-outline-success mt-2">Save</button><?php endif; ?>
        </form>

        <form method="post" class="mb-1 border-top pt-3">
          <?= csrf_field() ?><input type="hidden" name="action" value="toggle_public_directory">
          <label class="form-label small fw-semibold">Public missing-persons directory</label>
          <div class="form-check form-switch mb-2">
            <input class="form-check-input" type="checkbox" role="switch" name="publish_public" id="pubdir"
                   <?= (int)$case['is_public'] === 1 ? 'checked' : '' ?>>
            <label class="form-check-label small" for="pubdir">
              Publish this case on the public "Missing Persons" page (searchable)
            </label>
          </div>
          <div class="d-flex gap-3 small mb-2">
            <div class="form-check">
              <input class="form-check-input" type="checkbox" name="pub_age" id="pubAge2"
                     <?= str_contains((string)$case['public_fields'], 'AGE') ? 'checked' : '' ?>>
              <label class="form-check-label" for="pubAge2">Show age</label>
            </div>
            <div class="form-check">
              <input class="form-check-input" type="checkbox" name="pub_gender" id="pubGender2"
                     <?= str_contains((string)$case['public_fields'], 'GENDER') ? 'checked' : '' ?>>
              <label class="form-check-label" for="pubGender2">Show gender</label>
            </div>
          </div>
          <textarea class="form-control form-control-sm mb-2" name="public_description" rows="2"
                    placeholder="Short public description (no contact details / private addresses)"><?= e($case['public_description'] ?? '') ?></textarea>
          <button class="btn btn-sm btn-outline-primary">Save directory settings</button>
          <div class="form-text small">Unchecking the switch hides the case from the public directory immediately.</div>
        </form>

        <form method="post" class="mb-3">
          <?= csrf_field() ?><input type="hidden" name="action" value="assign_officer">
          <label class="form-label small">Assign investigation officer</label>
          <div class="d-flex gap-2">
            <select class="form-select" name="officer_id">
              <?php foreach ($officers as $o): ?>
                <option value="<?= (int)$o['id'] ?>" <?= (int)$case['assigned_officer'] === (int)$o['id'] ? 'selected' : '' ?>><?= e($o['full_name']) ?></option>
              <?php endforeach; ?>
            </select>
            <button class="btn btn-outline-primary">Assign</button>
          </div>
        </form>

        <form method="post" class="mb-1">
          <?= csrf_field() ?><input type="hidden" name="action" value="link_family">
          <label class="form-label small">Link family member</label>
          <div class="d-flex gap-2 mb-2">
            <select class="form-select" name="user_id">
              <?php foreach ($famUsers as $fu): ?>
                <option value="<?= (int)$fu['id'] ?>"><?= e($fu['full_name']) ?></option>
              <?php endforeach; ?>
            </select>
            <input class="form-control" style="max-width:120px" name="relationship" placeholder="Relation">
            <button class="btn btn-outline-primary">Link</button>
          </div>
          <div class="form-check">
            <input class="form-check-input" type="checkbox" name="authorize_notifications" id="authnotif" checked>
            <label class="form-check-label small" for="authnotif">Authorized for Telegram notifications</label>
          </div>
        </form>
      </div>
    </div>
  </div>

  <div class="col-lg-8">
    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Reference photos (AI index)</div>
      <div class="card-body">
        <div class="row g-3 mb-3">
          <?php if (!$references): ?>
            <p class="text-secondary mb-0">No reference photos yet - AI matching cannot run until at least one is indexed.</p>
          <?php endif; ?>
          <?php foreach ($references as $r): ?>
            <div class="col-6 col-md-3">
              <img class="img-thumbnail w-100" src="<?= url('media.php?f=' . (int)$r['id']) ?>" alt="reference">
              <div class="small text-secondary mt-1 text-truncate" title="<?= e($r['file_uuid']) ?>"><?= e($r['file_uuid']) ?></div>
              <form method="post" class="mt-1">
                <?= csrf_field() ?>
                <input type="hidden" name="action" value="toggle_photo_public">
                <input type="hidden" name="media_id" value="<?= (int)$r['id'] ?>">
                <div class="form-check form-switch">
                  <input class="form-check-input" type="checkbox" role="switch" name="make_public" id="photoPub<?= (int)$r['id'] ?>"
                         <?= (int)($r['is_public'] ?? 0) === 1 ? 'checked' : '' ?>
                         <?= (int)$case['is_public'] === 1 ? '' : 'disabled' ?>>
                  <label class="form-check-label small" for="photoPub<?= (int)$r['id'] ?>">Public photo</label>
                </div>
                <button class="btn btn-sm btn-outline-secondary py-0">Save</button>
              </form>
            </div>
          <?php endforeach; ?>
        </div>
        <?php if ((int)$case['is_public'] !== 1): ?>
          <p class="small text-secondary mb-0">Approve the case for the public directory first to enable photo publication.</p>
        <?php endif; ?>
        <form method="post" enctype="multipart/form-data" class="row g-2">
          <?= csrf_field() ?><input type="hidden" name="action" value="add_reference">
          <div class="col"><input class="form-control" type="file" name="photo" accept="image/jpeg,image/png,image/webp" required></div>
          <div class="col-auto"><button class="btn btn-primary">Upload + index</button></div>
        </form>
        <div class="form-text">If several people appear in the photo, the largest detected person is indexed (shown in the result note).</div>
      </div>
    </div>

    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Telegram public channel</div>
      <div class="card-body">
        <?php if (!$channelReady): ?>
          <div class="alert alert-warning small mb-2">
            Telegram is not fully configured: set the bot token and the public channel ID on the
            <a href="<?= url('admin/telegram.php') ?>">Telegram page</a>.
          </div>
        <?php elseif (!$channelOn): ?>
          <div class="alert alert-secondary small mb-2">Public channel announcements are currently disabled (Telegram page).</div>
        <?php endif; ?>
        <div class="d-flex flex-wrap gap-2 mb-3">
          <form method="post">
            <?= csrf_field() ?><input type="hidden" name="action" value="publish_telegram">
            <input type="hidden" name="announcement_type" value="MISSING_ALERT">
            <button class="btn btn-outline-danger" <?= ($case['is_public'] && $channelReady && $channelOn) ? '' : 'disabled' ?>>
              Publish MISSING_ALERT
            </button>
          </form>
          <form method="post">
            <?= csrf_field() ?><input type="hidden" name="action" value="publish_telegram">
            <input type="hidden" name="announcement_type" value="FOUND_ALERT">
            <button class="btn btn-outline-success" <?= ($case['status'] === FOUND_STATUS && $channelReady && $channelOn) ? '' : 'disabled' ?>>
              Publish FOUND_ALERT
            </button>
          </form>
        </div>
        <div class="form-text mb-3">
          MISSING_ALERT requires the case to be public. FOUND_ALERT requires status VERIFIED FOUND.
          One announcement per type per case - duplicates are impossible (database constraint).
        </div>
        <div class="table-responsive">
          <table class="table table-sm mb-0">
            <thead><tr><th>Type</th><th>Status</th><th>Message ID</th><th>Attempts</th><th>Sent</th><th>Error</th></tr></thead>
            <tbody>
            <?php if (!$publications): ?>
              <tr><td colspan="6" class="text-secondary small">No announcements for this case yet.</td></tr>
            <?php endif; ?>
            <?php foreach ($publications as $p): ?>
              <tr>
                <td class="small"><?= e(str_replace('_', ' ', $p['announcement_type'])) ?></td>
                <td><?= status_badge($p['status']) ?></td>
                <td class="font-monospace small"><?= e($p['telegram_message_id'] ?? '-') ?></td>
                <td class="small"><?= (int)$p['attempts'] ?></td>
                <td class="small text-secondary"><?= e($p['sent_at'] ?? '-') ?></td>
                <td class="small text-danger"><?= e(mb_strimwidth((string)($p['last_error'] ?? ''), 0, 60, '...')) ?></td>
              </tr>
            <?php endforeach; ?>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Quick AI compare (test image)</div>
      <div class="card-body">
        <form id="quickCompareForm" class="row g-2" onsubmit="return false;">
          <?= csrf_field() ?>
          <div class="col"><input class="form-control" type="file" id="qcFile" accept="image/jpeg,image/png,image/webp"></div>
          <div class="col-auto"><button class="btn btn-outline-primary" id="qcBtn">Compare</button></div>
        </form>
        <div id="qcResult" class="small mt-3"></div>
      </div>
    </div>

    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Family links</div>
      <div class="table-responsive">
        <table class="table table-sm mb-0">
          <thead><tr><th>Member</th><th>Relation</th><th>Notifications</th><th>Telegram</th></tr></thead>
          <tbody>
          <?php if (!$family): ?>
            <tr><td colspan="4" class="text-secondary">No family members linked.</td></tr>
          <?php endif; ?>
          <?php foreach ($family as $f): ?>
            <tr>
              <td><?= e($f['full_name']) ?> <span class="text-secondary small">(<?= e($f['username']) ?>)</span></td>
              <td><?= e($f['relationship']) ?></td>
              <td><?= $f['is_authorized_for_notifications'] ? '<span class="badge bg-success">Authorized</span>' : '<span class="badge bg-secondary">Not authorized</span>' ?></td>
              <td><?= ((int)$f['tg']) ? '<span class="badge bg-success">Linked</span>' : '<span class="badge bg-secondary">Not linked</span>' ?></td>
            </tr>
          <?php endforeach; ?>
          </tbody>
        </table>
      </div>
    </div>

    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Sightings (<?= count($sightList) ?>)</div>
      <div class="table-responsive">
        <table class="table table-sm mb-0 align-middle">
          <thead><tr><th>#</th><th>Location</th><th>Occurred</th><th>Source</th><th>Status</th><th></th></tr></thead>
          <tbody>
          <?php if (!$sightList): ?>
            <tr><td colspan="6" class="text-secondary">No sightings yet.</td></tr>
          <?php endif; ?>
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

    <div class="card shadow-sm">
      <div class="card-header fw-semibold">Case timeline</div>
      <ul class="list-group list-group-flush">
        <?php foreach ($historyList as $h): ?>
          <li class="list-group-item">
            <strong><?= e($h['changed_at']) ?></strong> - <?= e($h['old_status'] ?? '(new)') ?> &rarr;
            <?= status_badge($h['new_status']) ?>
            <?php if ($h['note']): ?><span class="text-secondary"> - <?= e($h['note']) ?></span><?php endif; ?>
            <span class="text-secondary small">(by <?= e($h['full_name'] ?? 'system') ?>)</span>
          </li>
        <?php endforeach; ?>
      </ul>
    </div>
  </div>
</div>

<?php if ($coords): ?>
<script>
  window.addEventListener('load', function () {
    if (typeof L === 'undefined') return;
    var map = L.map('caseMap').setView([<?= $coords[0] ?>, <?= $coords[1] ?>], 14);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {maxZoom: 19})
      .on('tileerror', function(){ document.getElementById('caseMap').innerHTML = 'Map tiles unavailable offline. Coords: <?= $coords[0] ?>, <?= $coords[1] ?>'; })
      .addTo(map);
    L.marker([<?= $coords[0] ?>, <?= $coords[1] ?>]).addTo(map).bindPopup('Last seen location');
  });
</script>
<?php endif; ?>
<script>
document.getElementById('qcBtn')?.addEventListener('click', async function () {
  const input = document.getElementById('qcFile');
  const out = document.getElementById('qcResult');
  if (!input.files.length) { out.innerHTML = '<span class="text-danger">Choose an image first.</span>'; return; }
  const fd = new FormData();
  fd.append('file', input.files[0]);
  fd.append('case_id', '<?= (int)$caseId ?>');
  out.textContent = 'Comparing...';
  try {
    const r = await window.ftFetch('<?= url('api/quick_compare.php') ?>', fd);
    if (!r.ok) { out.innerHTML = '<span class="text-danger">' + (r.error || 'Compare failed') + '</span>'; return; }
    const m = r.data;
    let html = 'Persons detected: ' + m.persons_detected + ' | method: ' + m.feature_method + ' | device: ' + m.device_used + '<br>';
    if (!m.top_matches.length) {
      html += '<span class="text-warning">No matches (case index has ' + (m.case_index?.references ?? 0) + ' reference photos).</span>';
    } else {
      html += m.top_matches.map(t => 'Reference ' + t.reference_id + ': <strong>' + (t.similarity * 100).toFixed(1) + '% similarity</strong>').join('<br>');
    }
    html += '<div class="text-secondary mt-2">Similarity is a visual measure, not identity probability.</div>';
    out.innerHTML = html;
  } catch (err) {
    out.innerHTML = '<span class="text-danger">' + err + '</span>';
  }
});
</script>
<?php page_footer(); ?>
