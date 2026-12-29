<?php
/**
 * FindTrack AI - PUBLIC "Found & Reunited" wall (no login required).
 *
 * Shows how many people have been found / recognised so far, with the names of
 * the found persons whose families consented to publication. Only cases that a
 * human officer confirmed (VERIFIED_FOUND / CLOSED with resolved date) appear.
 */
require_once __DIR__ . '/../config/bootstrap.php';

$stats = public_success_stats();
page_header('Found & Reunited', 'public-found', true);
?>
<div class="text-center py-2">
  <h1 class="h3 fw-bold mb-1">Found &amp; Reunited</h1>
  <p class="text-secondary">People found and recognised through FindTrack AI.
    Names appear only after <strong>human verification by an authorized officer</strong>
    and with the family's consent.</p>
</div>

<?php if (!$stats['ready']): ?>
  <div class="alert alert-secondary">
    Public statistics become available once MySQL is running and the FindTrack schema is imported
    (see <code>scripts\install.bat</code>).
  </div>
<?php else: ?>

<div class="row g-3 mb-4">
  <div class="col-6 col-md-4 col-lg">
    <div class="card shadow-sm h-100 border-start border-4 border-secondary">
      <div class="card-body py-3">
        <div class="fs-2 fw-bold lh-1"><?= (int)$stats['total_cases'] ?></div>
        <div class="text-secondary small mt-2">Cases reported</div>
      </div>
    </div>
  </div>
  <div class="col-6 col-md-4 col-lg">
    <div class="card shadow-sm h-100 border-start border-4 border-primary">
      <div class="card-body py-3">
        <div class="fs-2 fw-bold lh-1 text-primary"><?= (int)$stats['active_cases'] ?></div>
        <div class="text-secondary small mt-2">Active searches</div>
      </div>
    </div>
  </div>
  <div class="col-6 col-md-4 col-lg">
    <div class="card shadow-sm h-100 border-start border-4 border-success">
      <div class="card-body py-3">
        <div class="fs-2 fw-bold lh-1 text-success"><?= (int)$stats['found_cases'] ?></div>
        <div class="text-secondary small mt-2">Found &amp; reunited</div>
      </div>
    </div>
  </div>
  <div class="col-6 col-md-6 col-lg">
    <div class="card shadow-sm h-100 border-start border-4 border-info">
      <div class="card-body py-3">
        <div class="fs-2 fw-bold lh-1 text-info"><?= (int)$stats['verified_matches'] ?></div>
        <div class="text-secondary small mt-2">AI recognitions verified by officers</div>
      </div>
    </div>
  </div>
  <div class="col-12 col-md-6 col-lg">
    <div class="card shadow-sm h-100 border-start border-4 border-warning">
      <div class="card-body py-3">
        <div class="fs-2 fw-bold lh-1"><?= (int)$stats['verified_sightings'] ?></div>
        <div class="text-secondary small mt-2">Sightings confirmed</div>
      </div>
    </div>
  </div>
</div>

<div class="card shadow-sm mb-4">
  <div class="card-header fw-semibold d-flex flex-wrap justify-content-between align-items-center">
    <span>Reunited wall - people found through FindTrack</span>
    <span class="badge bg-success"><?= count($stats['wall']) ?> published</span>
  </div>
  <div class="card-body">
    <?php if (!$stats['wall']): ?>
      <div class="text-center text-secondary py-4">
        <div class="fs-4 mb-1">No reunions published yet</div>
        <div class="small">This wall updates automatically when an authorized officer confirms a case
          as <strong>Verified found</strong> and keeps it published with family consent.</div>
      </div>
    <?php else: ?>
      <div class="row g-3">
        <?php foreach ($stats['wall'] as $w): ?>
          <?php
            $initials = '';
            foreach (preg_split('/\s+/', trim($w['person_full_name'])) as $part) {
                if ($part !== '' && mb_strlen($initials) < 2) {
                    $initials .= mb_strtoupper(mb_substr($part, 0, 1));
                }
            }
            $whenLabel = date('d M Y', strtotime((string)($w['resolved_at'] ?: $w['updated_at'])));
          ?>
          <div class="col-12 col-md-6 col-lg-4">
            <div class="card h-100 border-success-subtle">
              <div class="card-body d-flex gap-3 align-items-start">
                <div class="rounded-circle bg-success-subtle text-success d-flex align-items-center justify-content-center fw-bold flex-shrink-0"
                     style="width:52px;height:52px;font-size:1.25rem;"><?= e($initials !== '' ? $initials : '?') ?></div>
                <div class="flex-grow-1" style="min-width:0;">
                  <div class="fw-semibold"><?= e($w['person_full_name']) ?><?php if ($w['person_age'] !== null): ?>, <span class="text-secondary fw-normal"><?= (int)$w['person_age'] ?> yrs</span><?php endif; ?></div>
                  <div class="font-monospace small text-secondary"><?= e($w['case_code']) ?></div>
                  <div class="mt-2"><?= status_badge($w['status']) ?></div>
                  <dl class="small mb-0 mt-2">
                    <?php if (!empty($w['last_seen_location'])): ?>
                      <div class="text-secondary">Last seen: <?= e($w['last_seen_location']) ?></div>
                    <?php endif; ?>
                    <div class="text-success-emphasis"><strong><?= $w['status'] === 'CLOSED' ? 'Reunited' : 'Verified' ?> on:</strong> <?= $whenLabel ?></div>
                  </dl>
                </div>
              </div>
            </div>
          </div>
        <?php endforeach; ?>
      </div>
    <?php endif; ?>
    <p class="text-secondary small mb-0 mt-3">
      Names are published only after an authorized investigation officer confirms the case as
      found and keeps it public (removable anytime from the case page). Contact details,
      photos and other personal data are never shown here.
    </p>
  </div>
</div>

<?php if ($stats['recent']): ?>
<div class="card shadow-sm mb-4">
  <div class="card-header fw-semibold">Recent AI recognitions (human-verified)</div>
  <div class="table-responsive">
    <table class="table table-sm align-middle mb-0">
      <thead><tr><th>Person</th><th>Case</th><th>AI similarity</th><th>Verified on</th><th>Verified by</th></tr></thead>
      <tbody>
        <?php foreach ($stats['recent'] as $r): ?>
        <tr>
          <td class="fw-semibold"><?= e($r['person_full_name']) ?></td>
          <td class="font-monospace small"><?= e($r['case_code']) ?></td>
          <td><span class="badge bg-info text-dark"><?= e(format_similarity($r['similarity'])) ?></span></td>
          <td class="small"><?= e(date('d M Y, H:i', strtotime((string)$r['decided_at']))) ?></td>
          <td class="small text-secondary"><?= e($r['reviewer'] ?? 'authorized reviewer') ?></td>
        </tr>
        <?php endforeach; ?>
      </tbody>
    </table>
  </div>
  <div class="card-body pt-2">
    <p class="text-secondary small mb-0">
      The AI similarity value is a visual similarity measure, not an identity probability -
      every row was confirmed manually by an authorized human reviewer before appearing here.
    </p>
  </div>
</div>
<?php endif; ?>
<?php endif; ?>

<div class="text-center mt-4">
  <a class="btn btn-primary" href="<?= url('public/missing-persons.php') ?>">Browse the missing persons directory</a>
  <a class="btn btn-outline-secondary" href="<?= url('public/report-sighting.php') ?>">Report a sighting</a>
</div>
<?php page_footer(); ?>
