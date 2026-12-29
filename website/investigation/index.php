<?php
/**
 * FindTrack AI - investigation dashboard: assigned cases.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN, ROLE_INVESTIGATION);

$pdo = db();
$cases = has_role(ROLE_ADMIN)
    ? $pdo->query('SELECT * FROM missing_person_cases ORDER BY updated_at DESC LIMIT 100')->fetchAll()
    : user_case_list(current_roles(), current_user_id());

// candidates awaiting review for the cases I can see
$pendingByCase = [];
$stmt = $pdo->query(
    "SELECT case_id, COUNT(*) c FROM ai_match_candidates WHERE review_status = 'PENDING_REVIEW' GROUP BY case_id"
);
foreach ($stmt->fetchAll() as $row) {
    $pendingByCase[(int)$row['case_id']] = (int)$row['c'];
}

page_header('Investigation', 'investigation');
?>
<h1 class="h3 fw-bold mb-1">Investigation dashboard</h1>
<p class="text-secondary mb-4">Cases assigned to you (admins see all). Review AI candidates after comparing them with reference photos.</p>

<div class="card shadow-sm">
  <div class="table-responsive">
    <table class="table table-hover align-middle mb-0">
      <thead><tr><th>Case</th><th>Person</th><th>Status</th><th>Pending candidates</th><th>Last seen</th><th></th></tr></thead>
      <tbody>
      <?php if (!$cases): ?>
        <tr><td colspan="6" class="text-center text-secondary py-4">No cases assigned to you yet.</td></tr>
      <?php endif; ?>
      <?php foreach ($cases as $c): ?>
        <tr>
          <td class="font-monospace small"><?= e($c['case_code']) ?></td>
          <td><?= e($c['person_full_name']) ?> <span class="small text-secondary">(<?= e((string)$c['person_age']) ?>)</span></td>
          <td><?= status_badge($c['status']) ?></td>
          <td><?= isset($pendingByCase[(int)$c['id']]) ? '<span class="badge bg-warning text-dark">' . $pendingByCase[(int)$c['id']] . '</span>' : '<span class="text-secondary">0</span>' ?></td>
          <td class="small text-secondary"><?= e($c['last_seen_location'] ?? '-') ?></td>
          <td><a class="btn btn-sm btn-outline-primary" href="<?= url('investigation/case_review.php?id=' . (int)$c['id']) ?>">Review</a></td>
        </tr>
      <?php endforeach; ?>
      </tbody>
    </table>
  </div>
</div>
<?php page_footer(); ?>
