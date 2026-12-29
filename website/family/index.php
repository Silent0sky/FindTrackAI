<?php
/**
 * FindTrack AI - family dashboard: linked cases (privacy-safe view),
 * in-app notifications, Telegram linking entry point.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_login();

$pdo = db();
$cases = user_case_list(current_roles(), current_user_id());

$notifs = $pdo->prepare(
    'SELECT * FROM notifications WHERE user_id = ? AND channel = "IN_APP" ORDER BY created_at DESC LIMIT 20'
);
$notifs->execute([current_user_id()]);
$notificationList = $notifs->fetchAll();

$tg = $pdo->prepare('SELECT * FROM telegram_accounts WHERE user_id = ? LIMIT 1');
$tg->execute([current_user_id()]);
$telegram = $tg->fetch();

page_header('My cases', 'family');
?>
<div class="d-flex flex-wrap justify-content-between align-items-center mb-3 gap-2">
  <h1 class="h3 fw-bold mb-0">My cases</h1>
  <?php if (has_role(ROLE_FAMILY) || has_role(ROLE_ADMIN)): ?>
    <a class="btn btn-primary" href="<?= url('family/submit_case.php') ?>">Submit missing person</a>
  <?php endif; ?>
</div>

<?php if (has_role(ROLE_FAMILY) && !$telegram): ?>
<div class="alert alert-info">
  You have not linked your Telegram account yet.
  <a href="<?= url('family/link.php') ?>">Generate a verification code</a> to start receiving
  authorized notifications on your phone.
</div>
<?php endif; ?>

<div class="row g-4">
  <div class="col-lg-8">
    <?php if (!$cases): ?>
      <div class="alert alert-secondary">No cases are linked to your account yet. Submit a missing person with the button above, or ask the administrator to link you.</div>
    <?php endif; ?>
    <?php foreach ($cases as $c): ?>
      <div class="card shadow-sm mb-3 <?= $c['status'] === 'DRAFT' ? 'border-warning' : '' ?>">
        <div class="card-body">
          <div class="d-flex justify-content-between">
            <h2 class="h5 fw-bold mb-1"><?= e($c['person_full_name']) ?>
              <span class="font-monospace small text-secondary"><?= e($c['case_code']) ?></span></h2>
            <?= status_badge($c['status']) ?>
          </div>
          <?php if ($c['status'] === 'DRAFT'): ?>
            <div class="alert alert-warning small py-2">Your submission is awaiting administrator review. Once approved, the case becomes active and starts receiving sightings.</div>
          <?php elseif ($c['status'] === 'PENDING_APPROVAL'): ?>
            <div class="alert alert-warning small py-2">The case is waiting for final approval.</div>
          <?php endif; ?>
          <p class="small text-secondary mb-1">Age <?= e((string)$c['person_age']) ?> | Last seen: <?= e($c['last_seen_location'] ?? '-') ?> (<?= e($c['last_seen_datetime'] ?? '-') ?>)</p>
          <p class="small mb-2"><?= nl2br(e($c['person_description'] ?? '')) ?></p>
          <?php if (has_role(ROLE_FAMILY)): ?>
            <a class="btn btn-sm btn-outline-primary" href="<?= url('family/sightings.php?case=' . (int)$c['id']) ?>">View verified sightings</a>
          <?php else: ?>
            <a class="btn btn-sm btn-outline-primary" href="<?= url('admin/case_detail.php?id=' . (int)$c['id']) ?>">Open case</a>
          <?php endif; ?>
        </div>
      </div>
    <?php endforeach; ?>
  </div>

  <div class="col-lg-4">
    <div class="card shadow-sm mb-3">
      <div class="card-header fw-semibold">Notifications</div>
      <div class="list-group list-group-flush">
        <?php if (!$notificationList): ?>
          <div class="list-group-item text-secondary">No notifications yet.</div>
        <?php endif; ?>
        <?php foreach ($notificationList as $n): ?>
          <div class="list-group-item">
            <div class="small fw-semibold"><?= e($n['subject'] ?: str_replace('_', ' ', $n['event_type'])) ?></div>
            <div class="small text-secondary"><?= e($n['created_at']) ?></div>
          </div>
        <?php endforeach; ?>
      </div>
    </div>
    <div class="card shadow-sm">
      <div class="card-header fw-semibold">Telegram</div>
      <div class="card-body small">
        <?php if ($telegram): ?>
          <span class="badge bg-success">Linked</span>
          <span class="text-secondary">chat <?= e($telegram['chat_id']) ?> since <?= e($telegram['linked_at']) ?></span>
        <?php else: ?>
          <span class="badge bg-secondary">Not linked</span>
          <a class="d-block mt-2" href="<?= url('family/link.php') ?>">Link my account &rarr;</a>
        <?php endif; ?>
      </div>
    </div>
  </div>
</div>
<?php page_footer(); ?>
