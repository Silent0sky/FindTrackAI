<?php
/**
 * FindTrack AI - PUBLIC missing-person directory (no login required).
 *
 * Shows ONLY cases an admin/officer approved for publication (is_public = 1)
 * with the fields approved in public_fields (age / gender). Family contact
 * details, private addresses, investigation notes and private photos are
 * never rendered here. Search by name, city or case ID + status filter.
 */
require_once __DIR__ . '/../config/bootstrap.php';

if (!db_schema_ready()) {
    page_header('Missing Persons', 'public-directory', true);
    echo '<div class="alert alert-secondary">The public directory becomes available once the '
        . 'FindTrack database is installed (run <code>scripts\install.bat</code>).</div>';
    page_footer();
    exit;
}
db_ensure_public_columns();

$pdo = db();
$q     = trim($_GET['q'] ?? '');
$city  = trim($_GET['city'] ?? '');
$cid   = trim($_GET['case_id'] ?? '');
$state = $_GET['status'] ?? '';   // '' | missing | found | closed

$where  = ['c.is_public = 1'];
$params = [];
if ($q !== '') {
    $where[] = 'c.person_full_name LIKE ?';
    $params[] = "%{$q}%";
}
if ($city !== '') {
    $where[] = 'c.last_seen_location LIKE ?';
    $params[] = "%{$city}%";
}
if ($cid !== '') {
    $where[] = 'c.case_code LIKE ?';
    $params[] = "%{$cid}%";
}
if ($state === 'missing') {
    $where[] = "c.status IN ('PENDING_APPROVAL','ACTIVE_MISSING','SIGHTING_RECEIVED','UNDER_REVIEW','PENDING_VERIFICATION')";
} elseif ($state === 'found') {
    $where[] = "c.status = 'VERIFIED_FOUND'";
} elseif ($state === 'closed') {
    $where[] = "c.status = 'CLOSED' AND c.resolved_at IS NOT NULL";
}

$sql = 'SELECT c.* FROM missing_person_cases c WHERE ' . implode(' AND ', $where)
     . ' ORDER BY c.status = "VERIFIED_FOUND", c.updated_at DESC LIMIT 60';
$stmt = $pdo->prepare($sql);
$stmt->execute($params);
$cases = $stmt->fetchAll();

// Photo lookup for the page (public media only)
$photoIds = [];
foreach ($cases as $c) {
    $photoIds[(int)$c['id']] = public_case_photo_id((int)$c['id']);
}

$dirStats = public_directory_stats();
page_header('Missing Persons Directory', 'public-directory', true);
?>
<h1 class="h3 fw-bold mb-1">Missing Persons Directory</h1>
<p class="text-secondary">
    Publicly approved cases only. Shown fields were approved for publication by the investigation
    team. If you recognise someone, <a href="<?= url('public/report-sighting.php') ?>">report a sighting</a> -
    no account is needed.
</p>

<div class="row g-3 mb-4">
    <div class="col-6 col-lg-4">
        <div class="card shadow-sm h-100 border-start border-4 border-primary">
            <div class="card-body py-3">
                <div class="fs-3 fw-bold lh-1 text-primary"><?= (int)$dirStats['public_active'] ?></div>
                <div class="text-secondary small mt-2">Currently listed as missing</div>
            </div>
        </div>
    </div>
    <div class="col-6 col-lg-4">
        <div class="card shadow-sm h-100 border-start border-4 border-success">
            <div class="card-body py-3">
                <div class="fs-3 fw-bold lh-1 text-success"><?= (int)$dirStats['found_published'] ?></div>
                <div class="text-secondary small mt-2">Found &amp; reunited (published)</div>
            </div>
        </div>
    </div>
    <div class="col-12 col-lg-4">
        <div class="card shadow-sm h-100 border-start border-4 border-secondary">
            <div class="card-body py-3">
                <div class="fs-3 fw-bold lh-1"><?= (int)$dirStats['public_total'] ?></div>
                <div class="text-secondary small mt-2">Total published cases</div>
            </div>
        </div>
    </div>
</div>

<div class="card shadow-sm mb-4">
    <div class="card-header">
        <form class="row g-2" method="get">
            <div class="col-md-3"><input class="form-control" name="q" value="<?= e($q) ?>" placeholder="Search by name"></div>
            <div class="col-md-3"><input class="form-control" name="city" value="<?= e($city) ?>" placeholder="Search by city / locality"></div>
            <div class="col-md-3"><input class="form-control" name="case_id" value="<?= e($cid) ?>" placeholder="Case ID (e.g. FT-2026-0001)"></div>
            <div class="col-md-2">
                <select class="form-select" name="status">
                    <option value="">All statuses</option>
                    <option value="missing" <?= $state === 'missing' ? 'selected' : '' ?>>Missing</option>
                    <option value="found" <?= $state === 'found' ? 'selected' : '' ?>>Found</option>
                    <option value="closed" <?= $state === 'closed' ? 'selected' : '' ?>>Closed (found)</option>
                </select>
            </div>
            <div class="col-md-1"><button class="btn btn-outline-secondary w-100">Filter</button></div>
        </form>
    </div>
    <div class="card-body">
        <?php if (!$cases): ?>
            <div class="text-center text-secondary py-5">
                <div class="fs-5">No cases match your search.</div>
                <div class="small mt-1">Only cases approved for public sharing appear here.</div>
            </div>
        <?php else: ?>
        <div class="row g-3">
            <?php foreach ($cases as $c): ?>
                <?php
                    $fields = explode(',', (string)$c['public_fields']);
                    $showAge    = in_array('AGE', $fields, true) && $c['person_age'] !== null;
                    $showGender = in_array('GENDER', $fields, true);
                    $photoId    = $photoIds[(int)$c['id']] ?? 0;
                    $isFound    = $c['status'] === 'VERIFIED_FOUND' || ($c['status'] === 'CLOSED' && $c['resolved_at'] !== null);
                ?>
                <div class="col-12 col-md-6 col-xl-4">
                    <div class="card h-100 shadow-sm <?= $isFound ? 'border-success-subtle' : '' ?>">
                        <div class="row g-0">
                            <div class="col-4 d-flex align-items-stretch">
                                <?php if ($photoId): ?>
                                    <img class="img-fluid rounded-start h-100" style="object-fit:cover"
                                         src="<?= url('media.php?f=' . $photoId) ?>" alt="Photo of <?= e($c['person_full_name']) ?>">
                                <?php else: ?>
                                    <div class="d-flex align-items-center justify-content-center bg-body-tertiary w-100 h-100 rounded-start">
                                        <span class="fs-1 text-secondary">&#128100;</span>
                                    </div>
                                <?php endif; ?>
                            </div>
                            <div class="col-8">
                                <div class="card-body py-2 ps-2">
                                    <div class="fw-semibold"><?= e($c['person_full_name']) ?></div>
                                    <div class="font-monospace small text-secondary"><?= e($c['case_code']) ?></div>
                                    <div class="small text-secondary mt-1">
                                        <?php if ($showAge): ?>Age <?= (int)$c['person_age'] ?> · <?php endif; ?>
                                        <?php if ($showGender): ?><?= e(ucfirst(strtolower((string)$c['person_gender']))) ?> · <?php endif; ?>
                                        <?= e($c['last_seen_location'] ?: 'Location not published') ?>
                                    </div>
                                    <div class="small text-secondary">
                                        Last seen: <?= e($c['last_seen_datetime'] ? date('d M Y', strtotime((string)$c['last_seen_datetime'])) : 'date not published') ?>
                                    </div>
                                    <div class="mt-2 d-flex flex-wrap gap-2 align-items-center">
                                        <?= status_badge($c['status']) ?>
                                        <a class="btn btn-sm btn-outline-primary" href="<?= url('public/case.php?id=' . (int)$c['id']) ?>">Details</a>
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            <?php endforeach; ?>
        </div>
        <?php endif; ?>
    </div>
</div>

<div class="alert alert-light border small text-secondary">
    <strong>Privacy notice:</strong> this directory contains only cases approved for public sharing.
    Family contact details, exact private addresses, investigation notes and AI candidate crops are
    never published. AI similarity scores are visual measures - every identification is confirmed by
    a human investigation officer before a case is marked found.
</div>
<?php page_footer(); ?>
