<?php
/**
 * FindTrack AI - family: Telegram account linking with one-time code.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_login();

$pdo = db();
$code = null;

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    // invalidate old unused codes, then issue a fresh one (10 minutes, single use)
    $pdo->prepare('UPDATE telegram_verification_codes SET used_at = NOW() WHERE user_id = ? AND used_at IS NULL')
        ->execute([current_user_id()]);
    $code = str_pad((string)random_int(0, 999999), 6, '0', STR_PAD_LEFT);
    $pdo->prepare('INSERT INTO telegram_verification_codes (user_id, code, expires_at) VALUES (?, ?, (NOW() + INTERVAL 10 MINUTE))')
        ->execute([current_user_id(), $code]);
    audit_log(current_user_id(), 'TG_CODE_ISSUED_SELF', 'user', (string)current_user_id(), []);
}

$tg = $pdo->prepare('SELECT * FROM telegram_accounts WHERE user_id = ? LIMIT 1');
$tg->execute([current_user_id()]);
$telegram = $tg->fetch();

page_header('Link Telegram', 'family');
?>
<div class="row justify-content-center">
  <div class="col-lg-7">
    <div class="card shadow-sm">
      <div class="card-header fw-semibold">Link your Telegram account</div>
      <div class="card-body">
        <?php if ($telegram): ?>
          <p><span class="badge bg-success">Linked</span> chat <code><?= e($telegram['chat_id']) ?></code> since <?= e($telegram['linked_at']) ?>.</p>
          <p class="small text-secondary">Open the bot and send <code>/unlink</code> to stop notifications, or /status to view your cases.</p>
        <?php endif; ?>

        <ol>
          <li>Open Telegram and search for your FindTrack AI bot (the one created with @BotFather).</li>
          <li>Press <strong>Start</strong> once (Telegram forbids bots messaging users who never started the bot).</li>
          <li>Generate a verification code below.</li>
          <li>Send <code>/link CODE</code> to the bot within 10 minutes.</li>
        </ol>

        <?php if ($code): ?>
          <div class="alert alert-success">
            Your one-time verification code:
            <span class="fs-4 fw-bold font-monospace"><?= e($code) ?></span><br>
            <span class="small">Valid for 10 minutes and single use only.</span>
          </div>
        <?php endif; ?>

        <form method="post">
          <?= csrf_field() ?>
          <button class="btn btn-primary"><?= $telegram ? 'Generate a new code' : 'Generate verification code' ?></button>
        </form>
        <p class="small text-secondary mt-3 mb-0">
          Only authorized family members linked to a case by the administrator receive that case's
          notifications. Sensitive personal data is never posted in public Telegram channels.
        </p>
      </div>
    </div>
  </div>
</div>
<?php page_footer(); ?>
