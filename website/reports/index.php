<?php
/**
 * FindTrack AI - reports: per-case summary with CSV export.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN);

$pdo = db();
$cases = $pdo->query(
    'SELECT c.*,
        (SELECT COUNT(*) FROM sightings s WHERE s.case_id = c.id) AS sightings_count,
        (SELECT COUNT(*) FROM ai_match_candidates m WHERE m.case_id = c.id) AS candidates_total,
        (SELECT COUNT(*) FROM ai_match_candidates m WHERE m.case_id = c.id AND m.review_status = "VERIFIED") AS verified,
        (SELECT COUNT(*) FROM ai_match_candidates m WHERE m.case_id = c.id AND m.review_status = "REJECTED") AS rejected,
        (SELECT COUNT(*) FROM ai_match_candidates m WHERE m.case_id = c.id AND m.review_status = "PENDING_REVIEW") AS pending,
        (SELECT COUNT(*) FROM notifications n JOIN family_case_links f ON f.user_id = n.user_id AND f.case_id = c.id WHERE n.channel = "TELEGRAM" AND n.status = "SENT") AS tg_sent
     FROM missing_person_cases c ORDER BY c.created_at DESC'
)->fetchAll();

page_header('Reports', 'reports');
?>
<h1 class="h3 fw-bold mb-3">Case reports</h1>
<div class="card shadow-sm">
  <div class="table-responsive">
    <table class="table table-hover align-middle mb-0">
      <thead>
        <tr><th>Case</th><th>Person</th><th>Status</th><th>Sightings</th><th>Candidates</th><th>Verified</th><th>Rejected</th><th>Pending</th><th>Telegram sent</th><th>Export</th></tr>
      </thead>
      <tbody>
      <?php foreach ($cases as $c): ?>
        <tr>
          <td class="font-monospace small"><?= e($c['case_code']) ?></td>
          <td><?= e($c['person_full_name']) ?></td>
          <td><?= status_badge($c['status']) ?></td>
          <td><?= (int)$c['sightings_count'] ?></td>
          <td><?= (int)$c['candidates_total'] ?></td>
          <td><span class="badge bg-success"><?= (int)$c['verified'] ?></span></td>
          <td><span class="badge bg-danger"><?= (int)$c['rejected'] ?></span></td>
          <td><span class="badge bg-warning text-dark"><?= (int)$c['pending'] ?></span></td>
          <td><?= (int)$c['tg_sent'] ?></td>
          <td><a class="btn btn-sm btn-outline-secondary" href="<?= url('reports/export.php?case_id=' . (int)$c['id']) ?>">CSV</a></td>
        </tr>
      <?php endforeach; ?>
      </tbody>
    </table>
  </div>
</div>
<p class="small text-secondary mt-3">CSV export includes sightings with their AI candidates and review decisions - suitable for the project report appendix.</p>
<?php page_footer(); ?>
