<?php
/**
 * FindTrack AI - admin: Telegram configuration, linking codes, notifications log.
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN);

$pdo = db();

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $action = $_POST['action'] ?? '';
    if ($action === 'gen_code') {
        $uid = (int)($_POST['user_id'] ?? 0);
        if ($uid > 0) {
            // invalidate previous unused codes for this user, then issue a fresh 6-digit one
            $pdo->prepare('UPDATE telegram_verification_codes SET used_at = NOW() WHERE user_id = ? AND used_at IS NULL')
                ->execute([$uid]);
            $code = str_pad((string)random_int(0, 999999), 6, '0', STR_PAD_LEFT);
            $pdo->prepare('INSERT INTO telegram_verification_codes (user_id, code, expires_at) VALUES (?, ?, (NOW() + INTERVAL 10 MINUTE))')
                ->execute([$uid, $code]);
            audit_log(current_user_id(), 'TG_CODE_ISSUED', 'user', (string)$uid, []);
            flash('success', "Verification code generated for the selected user (valid 10 minutes, single use).");
        }
    } elseif ($action === 'test') {
        $uid = (int)($_POST['user_id'] ?? 0);
        $tg = $pdo->prepare('SELECT id FROM telegram_accounts WHERE user_id = ? AND is_active = 1 LIMIT 1');
        $tg->execute([$uid]);
        $acc = $tg->fetch();
        if ($acc) {
            enqueue_notification($uid, (int)$acc['id'], 'TEST_MESSAGE', 'FindTrack AI test message', [
                'portal_url' => env('APP_URL', 'http://localhost'),
            ]);
            flash('success', 'Test notification queued - the bot sends it within a few seconds.');
        } else {
            flash('warning', 'That user has no linked Telegram account yet.');
        }
    } elseif ($action === 'save_channel') {
        // Public channel configuration (admin only). The token is saved but
        // never rendered back into the form.
        $channelId = trim($_POST['channel_id'] ?? '');
        $enabled = isset($_POST['public_enabled']) ? '1' : '0';
        tg_save_setting('TELEGRAM_CHANNEL_ID', $channelId, current_user_id());
        tg_save_setting('TELEGRAM_PUBLIC_ENABLED', $enabled, current_user_id());
        $newToken = trim($_POST['bot_token'] ?? '');
        if ($newToken !== '') {
            if (!str_contains($newToken, ':')) {
                flash('danger', 'That does not look like a valid bot token (expected format 123456:ABC...). Nothing was saved.');
            } else {
                tg_save_setting('TELEGRAM_BOT_TOKEN', $newToken, current_user_id());
                audit_log(current_user_id(), 'TG_TOKEN_UPDATED', 'setting', 'TELEGRAM_BOT_TOKEN', []);
                flash('success', 'Bot token saved. Restart the bot (stop.bat then start.bat) to apply.');
            }
        }
        audit_log(current_user_id(), 'TG_CHANNEL_CONFIG', 'setting', 'TELEGRAM_CHANNEL_ID', ['enabled' => $enabled]);
        flash('success', 'Channel settings saved.');
    } elseif ($action === 'test_channel') {
        if (!tg_configured()) {
            flash('danger', 'Bot token is not configured yet.');
        } elseif (tg_channel_id() === '') {
            flash('danger', 'Set the public channel ID first (e.g. -1001234567890).');
        } else {
            try {
                queue_publication(0, 'TEST_CHANNEL',
                    'FindTrack AI channel test message. If you can read this, public announcements work.',
                    null);
                flash('success', 'Channel test queued - the bot publishes it within a few seconds.');
            } catch (Throwable $e) {
                flash('danger', 'Queueing failed: ' . $e->getMessage());
            }
        }
    }
    redirect(url('admin/telegram.php'));
}

$token = tg_token();
$tokenSet = $token !== '' && str_contains($token, ':');
$channelId = tg_channel_id();
$channelEnabled = tg_channel_enabled();

$familyUsers = $pdo->query(
    "SELECT u.id, u.full_name FROM users u
     JOIN user_roles ur ON ur.user_id = u.id JOIN roles r ON r.id = ur.role_id
     WHERE r.name = 'FAMILY_MEMBER' AND u.is_active = 1 ORDER BY u.full_name"
)->fetchAll();

$accounts = $pdo->query(
    'SELECT t.*, u.full_name, u.username FROM telegram_accounts t JOIN users u ON u.id = t.user_id ORDER BY t.linked_at DESC'
)->fetchAll();

$codes = $pdo->query(
    'SELECT v.*, u.username FROM telegram_verification_codes v JOIN users u ON u.id = v.user_id
     ORDER BY v.created_at DESC LIMIT 10'
)->fetchAll();

$notifs = $pdo->query(
    'SELECT n.*, u.username FROM notifications n LEFT JOIN users u ON u.id = n.user_id
     WHERE n.channel = "TELEGRAM" ORDER BY n.created_at DESC LIMIT 25'
)->fetchAll();

$publications = [];
try {
    $publications = $pdo->query(
        'SELECT p.*, c.case_code FROM telegram_publications p
         LEFT JOIN missing_person_cases c ON c.id = p.case_id
         ORDER BY p.updated_at DESC LIMIT 15'
    )->fetchAll();
} catch (Throwable) { $publications = []; }

page_header('Telegram', 'admin-telegram');
?>
<h1 class="h3 fw-bold mb-3">Telegram configuration</h1>

<div class="row g-4">
  <div class="col-lg-4">
    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Bot status</div>
      <div class="card-body">
        <p class="mb-2">Token in <code>config\.env</code>:
          <?= $tokenSet ? '<span class="badge bg-success">Configured</span>' : '<span class="badge bg-danger">Missing</span>' ?>
        </p>
        <ol class="small text-secondary ps-3 mb-0">
          <li>Create the bot with <strong>@BotFather</strong> on Telegram; copy the token.</li>
          <li>Paste it into <code>C:\FindTrackAI\config\.env</code> as <code>TELEGRAM_BOT_TOKEN=...</code></li>
          <li>Restart the bot (<code>stop.bat</code> then <code>start.bat</code>).</li>
          <li>Family members must open the bot and press <strong>Start</strong> once - Telegram forbids bots messaging users who never started the bot.</li>
        </ol>
      </div>
    </div>
    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Public channel announcements</div>
      <div class="card-body">
        <form method="post">
          <?= csrf_field() ?>
          <input type="hidden" name="action" value="save_channel">
          <div class="mb-2">
            <label class="form-label small">Public channel ID</label>
            <input class="form-control font-monospace" name="channel_id" value="<?= e($channelId) ?>"
                   placeholder="-1001234567890 (get it from @userinfobot after adding the bot)">
            <div class="form-text">Add the bot to your public channel as an <strong>administrator</strong> with &quot;Post messages&quot; permission.</div>
          </div>
          <div class="form-check form-switch mb-2">
            <input class="form-check-input" type="checkbox" role="switch" name="public_enabled" id="pubEnabled"
                   <?= $channelEnabled ? 'checked' : '' ?>>
            <label class="form-check-label small" for="pubEnabled">Enable public channel announcements</label>
          </div>
          <div class="mb-2">
            <label class="form-label small">Bot token (leave empty to keep the current one)</label>
            <input class="form-control font-monospace" type="password" name="bot_token" autocomplete="new-password"
                   placeholder="<?= $tokenSet ? 'Token already configured' : '123456789:AA... from @BotFather' ?>">
            <div class="form-text">Stored in the private database settings - it is never displayed again and never hard-coded.</div>
          </div>
          <button class="btn btn-primary">Save channel settings</button>
        </form>
        <form method="post" class="mt-3 border-top pt-3">
          <?= csrf_field() ?>
          <input type="hidden" name="action" value="test_channel">
          <button class="btn btn-outline-secondary btn-sm">Send test message to the channel</button>
        </form>
      </div>
    </div>

    <div class="card shadow-sm">
      <div class="card-header fw-semibold">Generate linking code</div>
      <div class="card-body">
        <form method="post" class="row g-2">
          <?= csrf_field() ?><input type="hidden" name="action" value="gen_code">
          <div class="col">
            <select class="form-select" name="user_id" required>
              <?php foreach ($familyUsers as $fu): ?>
                <option value="<?= (int)$fu['id'] ?>"><?= e($fu['full_name']) ?></option>
              <?php endforeach; ?>
            </select>
          </div>
          <div class="col-auto"><button class="btn btn-primary">Generate</button></div>
        </form>
        <div class="form-text">The family member sends <code>/link CODE</code> (or <code>/start CODE</code>) to the bot within 10 minutes.</div>
      </div>
    </div>
  </div>

  <div class="col-lg-8">
    <div class="card shadow-sm mb-4">
      <div class="card-header fw-semibold">Linked accounts</div>
      <div class="table-responsive">
        <table class="table table-sm align-middle mb-0">
          <thead><tr><th>User</th><th>Chat ID</th><th>Telegram</th><th>Linked</th><th>Actions</th></tr></thead>
          <tbody>
          <?php if (!$accounts): ?>
            <tr><td colspan="5" class="text-secondary">No accounts linked yet.</td></tr>
          <?php endif; ?>
          <?php foreach ($accounts as $a): ?>
            <tr>
              <td><?= e($a['full_name']) ?> <span class="text-secondary small">(<?= e($a['username']) ?>)</span></td>
              <td class="font-monospace small"><?= e($a['chat_id']) ?></td>
              <td class="small">@<?= e($a['username'] ?: '-') ?></td>
              <td class="small text-secondary"><?= e($a['linked_at']) ?></td>
              <td>
                <form method="post"><?= csrf_field() ?>
                  <input type="hidden" name="action" value="test">
                  <input type="hidden" name="user_id" value="<?= (int)$a['user_id'] ?>">
                  <button class="btn btn-sm btn-outline-primary">Send test</button>
                </form>
              </td>
            </tr>
          <?php endforeach; ?>
          </tbody>
        </table>
      </div>
    </div>

    <div class="row g-4">
      <div class="col-lg-6">
        <div class="card shadow-sm h-100">
          <div class="card-header fw-semibold">Recent verification codes</div>
          <div class="table-responsive">
            <table class="table table-sm mb-0">
              <thead><tr><th>Code</th><th>User</th><th>Expires</th><th>Used</th></tr></thead>
              <tbody>
              <?php foreach ($codes as $c): ?>
                <tr>
                  <td class="font-monospace"><?= e($c['code']) ?></td>
                  <td class="small"><?= e($c['username']) ?></td>
                  <td class="small"><?= e($c['expires_at']) ?></td>
                  <td><?= $c['used_at'] ? '<span class="badge bg-secondary">Used</span>' : '<span class="badge bg-success">Active</span>' ?></td>
                </tr>
              <?php endforeach; ?>
              </tbody>
            </table>
          </div>
        </div>
      </div>
      <div class="col-lg-6">
        <div class="card shadow-sm mb-4">
          <div class="card-header fw-semibold">Channel announcements (public)</div>
          <div class="table-responsive">
            <table class="table table-sm mb-0">
              <thead><tr><th>Case</th><th>Type</th><th>Status</th><th>Message ID</th><th>Attempts</th><th>Error</th></tr></thead>
              <tbody>
              <?php if (!$publications): ?>
                <tr><td colspan="6" class="text-secondary">No public announcements yet.</td></tr>
              <?php endif; ?>
              <?php foreach ($publications as $p): ?>
                <tr>
                  <td class="font-monospace small"><?= e($p['case_code'] ?? 'test') ?></td>
                  <td class="small"><?= e(str_replace('_', ' ', $p['announcement_type'])) ?></td>
                  <td><?= status_badge($p['status']) ?></td>
                  <td class="font-monospace small"><?= e($p['telegram_message_id'] ?? '-') ?></td>
                  <td class="small"><?= (int)$p['attempts'] ?></td>
                  <td class="small text-danger"><?= e(mb_strimwidth((string)($p['last_error'] ?? ''), 0, 50, '...')) ?></td>
                </tr>
              <?php endforeach; ?>
              </tbody>
            </table>
          </div>
          <div class="card-body small text-secondary pt-2 pb-1">
            One MISSING_ALERT and one FOUND_ALERT per case (duplicate prevention). Failed sends are
            retried automatically up to 5 times by the bot.
          </div>
        </div>

        <div class="card shadow-sm h-100">
          <div class="card-header fw-semibold">Telegram notification log</div>
          <div class="table-responsive">
            <table class="table table-sm mb-0">
              <thead><tr><th>User</th><th>Event</th><th>Status</th><th>Error</th></tr></thead>
              <tbody>
              <?php foreach ($notifs as $n): ?>
                <tr>
                  <td class="small"><?= e($n['username'] ?? '-') ?></td>
                  <td class="small"><?= e(str_replace('_', ' ', $n['event_type'])) ?></td>
                  <td><?= status_badge($n['status']) ?></td>
                  <td class="small text-danger"><?= e(mb_strimwidth((string)($n['error_message'] ?? ''), 0, 60, '...')) ?></td>
                </tr>
              <?php endforeach; ?>
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  </div>
</div>
<?php page_footer(); ?>
