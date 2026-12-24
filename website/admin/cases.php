<?php
/**
 * FindTrack AI - admin: case list + create case (with reference photo indexing).
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN);

$pdo = db();
$notice = '';

if ($_SERVER['REQUEST_METHOD'] === 'POST' && ($_POST['action'] ?? '') === 'create') {
    $name = trim($_POST['person_full_name'] ?? '');
    $age = (int)($_POST['person_age'] ?? 0);
    $gender = in_array($_POST['person_gender'] ?? '', ['MALE', 'FEMALE', 'OTHER', 'UNKNOWN'], true) ? $_POST['person_gender'] : 'UNKNOWN';
    $desc = trim($_POST['person_description'] ?? '');
    $loc = trim($_POST['last_seen_location'] ?? '');
    $lat = ($_POST['last_seen_lat'] ?? '') !== '' ? (float)$_POST['last_seen_lat'] : null;
    $lng = ($_POST['last_seen_lng'] ?? '') !== '' ? (float)$_POST['last_seen_lng'] : null;
    $seen = $_POST['last_seen_datetime'] ?? '';
    $publishNow = isset($_POST['publish_public']);
    $pubDesc = trim($_POST['public_description'] ?? '');
    $pubFields = [];
    if (isset($_POST['pub_age'])) { $pubFields[] = 'AGE'; }
    if (isset($_POST['pub_gender'])) { $pubFields[] = 'GENDER'; }

    if ($name === '') {
        flash('danger', "The missing person's registered name is required.");
    } else {
        $code = next_case_code($pdo);
        $stmt = $pdo->prepare(
            'INSERT INTO missing_person_cases
             (case_code, person_full_name, person_age, person_gender, person_description,
              last_seen_location, last_seen_lat, last_seen_lng, last_seen_datetime, status,
              is_public, public_approved_by, public_approved_at, public_fields, public_description, created_by)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)'
        );
        $stmt->execute([
            $code, $name, $age ?: null, $gender, $desc, $loc ?: null, $lat, $lng,
            $seen ?: null, 'ACTIVE_MISSING',
            $publishNow ? 1 : 0,
            $publishNow ? current_user_id() : null,
            $publishNow ? date('Y-m-d H:i:s') : null,
            implode(',', $pubFields), $pubDesc ?: null,
            current_user_id(),
        ]);
        $caseId = (int)$pdo->lastInsertId();
        $pdo->prepare('INSERT INTO case_status_history (case_id, new_status, changed_by, note) VALUES (?, ?, ?, ?)')
            ->execute([$caseId, 'ACTIVE_MISSING', current_user_id(), 'Case registered and activated by admin']);
        audit_log(current_user_id(), 'CASE_CREATE', 'case', $code, ['name' => $name, 'public' => $publishNow]);

        // Optional reference photo at creation time -> store + index immediately
        if (!empty($_FILES['reference_photo']['name'])) {
            $media = store_private_upload('reference_photo', 'reference', $caseId, current_user_id(), (string)$_FILES['reference_photo']['name']);
            if ($media) {
                $res = ai_index_reference((string)$caseId, $media['uuid'], $media['abs_path']);
                if ($res['ok'] ?? false) {
                    flash('success', "Case {$code} registered; reference photo indexed ({$res['note']}).");
                } else {
                    flash('warning', "Case {$code} registered, but AI indexing failed: " . ($res['error'] ?? $res['detail'] ?? 'unknown')
                        . ' - you can retry from the case page.');
                }
            }
            redirect(url("admin/case_detail.php?id={$caseId}"));
        }
        flash('success', "Case {$code} registered.");
        redirect(url("admin/case_detail.php?id={$caseId}"));
    }
}

// Filters
$q = trim($_GET['q'] ?? '');
$status = $_GET['status'] ?? '';
$where = [];
$params = [];
if ($q !== '') {
    $where[] = '(person_full_name LIKE ? OR case_code LIKE ?)';
    $params[] = "%{$q}%";
    $params[] = "%{$q}%";
}
if ($status !== '' && in_array($status, CASE_STATUSES, true)) {
    $where[] = 'status = ?';
    $params[] = $status;
}
$sql = 'SELECT c.*,
        (SELECT COUNT(*) FROM ai_match_candidates m WHERE m.case_id = c.id) AS candidates,
        (SELECT COUNT(*) FROM sightings s WHERE s.case_id = c.id AND s.status = "PENDING_REVIEW") AS pending_sightings
        FROM missing_person_cases c' . ($where ? ' WHERE ' . implode(' AND ', $where) : '') . '
        ORDER BY c.updated_at DESC LIMIT 200';
$stmt = $pdo->prepare($sql);
$stmt->execute($params);
$cases = $stmt->fetchAll();

page_header('Cases', 'admin-cases');
?>
<div class="d-flex justify-content-between align-items-center mb-3">
  <h1 class="h3 fw-bold mb-0">Missing person cases</h1>
</div>

<div class="row g-4">
  <div class="col-lg-4">
    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Register new case</div>
      <div class="card-body">
        <form method="post" enctype="multipart/form-data">
          <?= csrf_field() ?>
          <input type="hidden" name="action" value="create">
          <div class="mb-2">
            <label class="form-label">Missing person's registered name *</label>
            <input class="form-control" name="person_full_name" required>
          </div>
          <div class="row g-2 mb-2">
            <div class="col-4">
              <label class="form-label">Age</label>
              <input class="form-control" type="number" name="person_age" min="0" max="120">
            </div>
            <div class="col-8">
              <label class="form-label">Gender</label>
              <select class="form-select" name="person_gender">
                <option value="UNKNOWN">Unknown</option>
                <option value="MALE">Male</option>
                <option value="FEMALE">Female</option>
                <option value="OTHER">Other</option>
              </select>
            </div>
          </div>
          <div class="mb-2">
            <label class="form-label">Description</label>
            <textarea class="form-control" name="person_description" rows="2" placeholder="Height, build, clothing, identifiers"></textarea>
          </div>
          <div class="mb-2">
            <label class="form-label">Last seen location</label>
            <input class="form-control" name="last_seen_location">
          </div>
          <div class="row g-2 mb-2">
            <div class="col-6">
              <label class="form-label">Latitude</label>
              <input class="form-control" name="last_seen_lat" placeholder="28.6139">
            </div>
            <div class="col-6">
              <label class="form-label">Longitude</label>
              <input class="form-control" name="last_seen_lng" placeholder="77.2090">
            </div>
          </div>
          <div class="mb-2">
            <label class="form-label">Last seen date/time</label>
            <input class="form-control" type="datetime-local" name="last_seen_datetime">
          </div>
          <div class="mb-3">
            <label class="form-label">Reference photo (JPG/PNG/WebP, <?= e(env_int('MAX_IMAGE_MB', 15)) ?> MB max)</label>
            <input class="form-control" type="file" name="reference_photo" accept="image/jpeg,image/png,image/webp">
            <div class="form-text">Stored privately and indexed for AI matching. Add more later from the case page.</div>
          </div>
          <div class="border rounded p-2 mb-3 bg-body-tertiary">
            <div class="form-check form-switch mb-1">
              <input class="form-check-input" type="checkbox" name="publish_public" id="pubNow" role="switch">
              <label class="form-check-label small fw-semibold" for="pubNow">Publish to the public directory immediately</label>
            </div>
            <div class="small text-secondary mb-2">The case appears on the public "Missing Persons" page. You can unpublish anytime.</div>
            <div class="d-flex gap-3 small">
              <div class="form-check"><input class="form-check-input" type="checkbox" name="pub_age" id="pubAge"><label class="form-check-label" for="pubAge">Show age publicly</label></div>
              <div class="form-check"><input class="form-check-input" type="checkbox" name="pub_gender" id="pubGender"><label class="form-check-label" for="pubGender">Show gender publicly</label></div>
            </div>
            <textarea class="form-control form-control-sm mt-2" name="public_description" rows="2"
                      placeholder="Short public description (safe to share, no contact details)"></textarea>
          </div>
          <button class="btn btn-primary w-100">Register case</button>
        </form>
      </div>
    </div>
  </div>

  <div class="col-lg-8">
    <div class="card shadow-sm">
      <div class="card-header">
        <form class="row g-2" method="get">
          <div class="col"><input class="form-control" name="q" value="<?= e($q) ?>" placeholder="Search name or case code"></div>
          <div class="col-auto">
            <select class="form-select" name="status">
              <option value="">All statuses</option>
              <?php foreach (CASE_STATUSES as $s): ?>
                <option value="<?= $s ?>" <?= $status === $s ? 'selected' : '' ?>><?= e(ucwords(strtolower(str_replace('_', ' ', $s)))) ?></option>
              <?php endforeach; ?>
            </select>
          </div>
          <div class="col-auto"><button class="btn btn-outline-secondary">Filter</button></div>
        </form>
      </div>
      <div class="table-responsive">
        <table class="table table-hover align-middle mb-0">
          <thead><tr><th>Case</th><th>Person</th><th>Age</th><th>Status</th><th>Candidates</th><th>Pending sightings</th><th>Public</th><th>Last seen</th><th></th></tr></thead>
          <tbody>
          <?php if (!$cases): ?>
            <tr><td colspan="9" class="text-center text-secondary py-4">No cases found. Register the first case on the left.</td></tr>
          <?php endif; ?>
          <?php foreach ($cases as $c): ?>
            <tr>
              <td class="font-monospace small"><?= e($c['case_code']) ?></td>
              <td><?= e($c['person_full_name']) ?></td>
              <td><?= e((string)$c['person_age']) ?></td>
              <td><?= status_badge($c['status']) ?></td>
              <td><?= (int)$c['candidates'] ?></td>
              <td><?= (int)$c['pending_sightings'] ?></td>
              <td><?= (int)$c['is_public'] === 1 ? '<span class="badge bg-success">Published</span>' : '<span class="badge bg-secondary">Private</span>' ?></td>
              <td class="small text-secondary"><?= e($c['last_seen_datetime'] ?? '-') ?></td>
              <td><a class="btn btn-sm btn-outline-primary" href="<?= url('admin/case_detail.php?id=' . (int)$c['id']) ?>">Open</a></td>
            </tr>
          <?php endforeach; ?>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</div>
<?php page_footer(); ?>
