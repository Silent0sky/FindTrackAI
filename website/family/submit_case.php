<?php
/**
 * FindTrack AI - family: submit missing-person details.
 * Creates a DRAFT case visible to the submitting family member and the admin;
 * the admin approves it (-> ACTIVE_MISSING) and can then publish it.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_FAMILY, ROLE_ADMIN);

$pdo = db();

if ($_SERVER['REQUEST_METHOD'] === 'POST' && ($_POST['action'] ?? '') === 'submit') {
    $name = trim($_POST['person_full_name'] ?? '');
    $age = (int)($_POST['person_age'] ?? 0);
    $gender = in_array($_POST['person_gender'] ?? '', ['MALE', 'FEMALE', 'OTHER', 'UNKNOWN'], true) ? $_POST['person_gender'] : 'UNKNOWN';
    $desc = trim($_POST['person_description'] ?? '');
    $loc = trim($_POST['last_seen_location'] ?? '');
    $lat = ($_POST['last_seen_lat'] ?? '') !== '' ? (float)$_POST['last_seen_lat'] : null;
    $lng = ($_POST['last_seen_lng'] ?? '') !== '' ? (float)$_POST['last_seen_lng'] : null;
    $seen = $_POST['last_seen_datetime'] ?? '';

    if ($name === '' || mb_strlen($name) < 2) {
        flash('danger', 'Please enter the full name of the missing person.');
    } else {
        $code = next_case_code($pdo);
        $stmt = $pdo->prepare(
            'INSERT INTO missing_person_cases
             (case_code, person_full_name, person_age, person_gender, person_description,
              last_seen_location, last_seen_lat, last_seen_lng, last_seen_datetime, status, created_by)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, "DRAFT", ?)'
        );
        $stmt->execute([
            $code, $name, $age ?: null, $gender, $desc, $loc ?: null, $lat, $lng,
            $seen ?: null, current_user_id(),
        ]);
        $caseId = (int)$pdo->lastInsertId();

        // The submitting family member is linked immediately (authorized for notifications)
        $pdo->prepare(
            'INSERT INTO family_case_links (case_id, user_id, relationship, is_authorized_for_notifications)
             VALUES (?, ?, ?, 1)'
        )->execute([$caseId, current_user_id(), trim($_POST['relationship'] ?? 'RELATIVE') ?: 'RELATIVE']);

        $pdo->prepare('INSERT INTO case_status_history (case_id, new_status, changed_by, note) VALUES (?, ?, ?, ?)')
            ->execute([$caseId, 'DRAFT', current_user_id(), 'Missing person submitted by family member']);
        audit_log(current_user_id(), 'CASE_SUBMITTED', 'case', $code, ['name' => $name]);

        // Optional reference photo -> stored privately + indexed (best effort)
        if (!empty($_FILES['reference_photo']['name'])) {
            $media = store_private_upload('reference_photo', 'reference', $caseId, current_user_id(), (string)$_FILES['reference_photo']['name']);
            if ($media) {
                $res = ai_index_reference((string)$caseId, $media['uuid'], $media['abs_path']);
                flash($res['ok'] ?? false ? 'success' : 'warning',
                    ($res['ok'] ?? false)
                        ? 'Reference photo stored and indexed for AI matching.'
                        : 'Reference photo stored; AI indexing failed (you can retry when the AI service runs).');
            }
        }
        flash('success', "Missing person {$code} submitted. The administrator reviews the case and activates it.");
        redirect(url('family/index.php'));
    }
}

page_header('Submit missing person', 'family');
?>
<div class="row justify-content-center">
  <div class="col-lg-8">
    <div class="card shadow-sm">
      <div class="card-header fw-semibold">Submit missing-person details</div>
      <div class="card-body">
        <div class="alert alert-info small">
          After submission your case starts as <strong>Draft</strong> and is reviewed by the
          administrator. Once approved it becomes <strong>Active missing</strong> and - if the
          administrator publishes it - visible on the public missing-persons directory so citizens
          can submit sightings. You are linked to the case automatically and receive status updates.
        </div>
        <form method="post" enctype="multipart/form-data">
          <?= csrf_field() ?>
          <input type="hidden" name="action" value="submit">
          <div class="row g-3">
            <div class="col-md-8">
              <label class="form-label">Missing person's full name *</label>
              <input class="form-control" name="person_full_name" required>
            </div>
            <div class="col-md-4">
              <label class="form-label">Your relationship *</label>
              <input class="form-control" name="relationship" placeholder="e.g. Father, Sister" required>
            </div>
            <div class="col-6 col-md-3">
              <label class="form-label">Age</label>
              <input class="form-control" type="number" name="person_age" min="0" max="120">
            </div>
            <div class="col-6 col-md-4">
              <label class="form-label">Gender</label>
              <select class="form-select" name="person_gender">
                <option value="UNKNOWN">Unknown</option>
                <option value="MALE">Male</option>
                <option value="FEMALE">Female</option>
                <option value="OTHER">Other</option>
              </select>
            </div>
            <div class="col-md-5">
              <label class="form-label">Last seen date/time</label>
              <input class="form-control" type="datetime-local" name="last_seen_datetime">
            </div>
            <div class="col-12">
              <label class="form-label">Description</label>
              <textarea class="form-control" name="person_description" rows="3"
                        placeholder="Height, build, clothing, identifiers (this text stays private; the admin writes the public description)"></textarea>
            </div>
            <div class="col-md-8">
              <label class="form-label">Last seen location (city / locality)</label>
              <input class="form-control" name="last_seen_location" placeholder="e.g. Rampur City Park main gate">
            </div>
            <div class="col-md-2">
              <label class="form-label">Latitude</label>
              <input class="form-control" name="last_seen_lat" placeholder="28.6139">
            </div>
            <div class="col-md-2">
              <label class="form-label">Longitude</label>
              <input class="form-control" name="last_seen_lng" placeholder="77.2090">
            </div>
            <div class="col-12">
              <label class="form-label">Reference photograph (JPG/PNG/WebP, <?= e(env_int('MAX_IMAGE_MB', 15)) ?> MB max)</label>
              <input class="form-control" type="file" name="reference_photo" accept="image/jpeg,image/png,image/webp">
              <div class="form-text">A clear frontal photo gives the best AI matching results. It is stored privately; nothing is published automatically.</div>
            </div>
            <div class="col-12">
              <button class="btn btn-primary">Submit missing person</button>
              <a class="btn btn-outline-secondary" href="<?= url('family/index.php') ?>">Cancel</a>
            </div>
          </div>
        </form>
      </div>
    </div>
  </div>
</div>
<?php page_footer(); ?>
