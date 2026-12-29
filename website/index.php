<?php
/**
 * FindTrack AI - public landing page.
 *
 * Public section shows live aggregate statistics (how many people have been
 * found / reunited and how many AI recognitions were human-verified) plus the
 * "Found & Reunited" wall with the published names. Names appear here ONLY
 * when an authorized officer closes a case as found and keeps it published;
 * every AI candidate still requires human verification.
 */
require_once __DIR__ . '/config/bootstrap.php';

$aiUp = false;
$aiInfo = ai_health(3);
if ($aiInfo['ok'] ?? false) {
    $aiUp = true;
}
$stats = public_success_stats();
page_header('Welcome', 'home', true);
?>
<div class="row align-items-center g-5 py-3">
  <div class="col-lg-7">
    <h1 class="display-5 fw-bold">FindTrack AI</h1>
    <p class="fs-5 text-secondary">
      AI-powered <strong>missing person sighting assistance</strong> system - a local-first
      prototype that compares submitted photos and short videos against registered case
      reference images and produces candidate matches for trained human reviewers.
    </p>
    <div class="alert alert-warning">
      <strong>Important:</strong> similarity scores produced by the AI are visual similarity
      measures, <strong>not identity probabilities</strong>. No person is ever declared "found"
      automatically - every candidate is marked
      <span class="badge warning text-dark">Pending human verification</span>
      until an authorized investigation officer confirms it.
    </div>
    <div class="d-flex flex-wrap gap-2">
      <a href="public/missing-persons.php" class="btn btn-primary btn-lg px-4">Missing persons directory</a>
      <a href="public/report-sighting.php" class="btn btn-warning btn-lg px-4">Report a sighting</a>
      <a href="public/found.php" class="btn btn-outline-success btn-lg px-4">Found &amp; reunited</a>
      <a href="login.php" class="btn btn-outline-secondary btn-lg px-4">Sign in</a>
    </div>
    <p class="text-secondary small mt-2">
      All public pages work without an account. Only authorized staff and family members sign in.
    </p>
    <p class="text-secondary small mt-4">
      This deployment runs entirely on the local machine: XAMPP Apache + MySQL, a Python
      FastAPI AI service (YOLO + DINOv2 with CPU fallback), a Telegram notification bot,
      and remote HTTPS access through Cloudflare Tunnel. Databases 3306 and the AI port 8001
      are never exposed publicly.
    </p>
  </div>
  <div class="col-lg-5">
    <div class="card shadow-sm">
      <div class="card-header fw-semibold">System status</div>
      <div class="card-body">
        <ul class="list-group list-group-flush">
          <li class="list-group-item d-flex justify-content-between">
            <span>Web portal</span><span class="badge bg-success">Online</span>
          </li>
          <li class="list-group-item d-flex justify-content-between">
            <span>AI service</span>
            <span class="badge <?= $aiUp ? 'bg-success' : 'bg-danger' ?>"><?= $aiUp ? 'Online' : 'Offline' ?></span>
          </li>
          <?php if ($aiUp): ?>
          <li class="list-group-item d-flex justify-content-between">
            <span>AI device</span>
            <span class="badge bg-secondary"><?= e($aiInfo['device']['detector_device'] ?? 'n/a') ?></span>
          </li>
          <?php endif; ?>
          <li class="list-group-item d-flex justify-content-between">
            <span>Database</span>
            <span class="badge <?= db_schema_ready() ? 'bg-success' : 'bg-danger' ?>"><?= db_schema_ready() ? 'Connected' : 'Not ready' ?></span>
          </li>
        </ul>
      </div>
    </div>
    <p class="small text-secondary mt-3">
      Prototype notice: this is an authorized missing-person assistance demonstration with
      fictional data only. It is not a public surveillance or unrestricted biometric
      identification system.
    </p>
  </div>
</div>

<?php if ($stats['ready']): ?>
<!-- =================================================================
     PUBLIC IMPACT: found / recognised counters + success wall
     ================================================================= -->
<section id="impact" class="mt-4 pt-2">
  <div class="d-flex flex-wrap align-items-center justify-content-between mb-3 gap-2">
    <div>
      <h2 class="h3 fw-bold mb-0">Found &amp; recognised so far</h2>
      <div class="text-secondary small">
        Live counters from the local database - updated the moment an officer verifies a match.
      </div>
    </div>
    <span class="badge bg-success-subtle text-success border border-success-subtle">Updated automatically</span>
  </div>

  <!-- Aggregate counters -->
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

  <!-- Success wall: published names of found people -->
  <div class="card shadow-sm mb-4">
    <div class="card-header fw-semibold d-flex flex-wrap justify-content-between align-items-center">
      <span>Reunited wall - people found through FindTrack</span>
      <span class="badge bg-success"><?= count($stats['wall']) ?> published</span>
    </div>
    <div class="card-body">
      <?php if (!$stats['wall']): ?>
        <div class="text-center text-secondary py-4">
          <div class="fs-4 mb-1">No reunions published yet</div>
          <div class="small">This wall updates automatically when an authorized officer marks a
            case as <strong>Match verified</strong> or <strong>Closed - found</strong> and keeps
            it published with family consent.</div>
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
              $when = $w['resolved_at'] ?: $w['updated_at'];
              $whenLabel = date('d M Y', strtotime((string)$when));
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
                      <div class="text-success-emphasis"><strong><?= $w['status'] === 'CLOSED_FOUND' ? 'Reunited' : 'Verified' ?> on:</strong> <?= $whenLabel ?></div>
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

  <!-- Recent verified AI recognitions -->
  <?php if ($stats['recent']): ?>
  <div class="card shadow-sm mb-4">
    <div class="card-header fw-semibold">Recent AI recognitions (human-verified)</div>
    <div class="table-responsive">
      <table class="table table-sm align-middle mb-0">
        <thead>
          <tr><th>Person</th><th>Case</th><th>AI similarity</th><th>Verified on</th><th>Verified by</th></tr>
        </thead>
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
</section>
<?php elseif (db_schema_ready() === false): ?>
  <div class="alert alert-light border text-secondary small mt-3">
    Public statistics appear here once MySQL is running and the FindTrack schema is imported
    (see <code>scripts\install.bat</code>).
  </div>
<?php endif; ?>
<?php page_footer(); ?>
