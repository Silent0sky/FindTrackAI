<?php
/**
 * FindTrack AI - login page (throttled, audited, CSRF-protected).
 */
require_once __DIR__ . '/config/bootstrap.php';

if (is_logged_in()) {
    redirect(url('dashboard/index.php'));
}

$error = '';
if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    [$ok, $error] = login($_POST['username'] ?? '', $_POST['password'] ?? '');
    if ($ok) {
        redirect(url('dashboard/index.php'));
    }
}
page_header('Sign in', 'login', true);
?>
<div class="row justify-content-center mt-5">
  <div class="col-md-5 col-lg-4">
    <div class="card shadow-sm">
      <div class="card-body p-4">
        <h1 class="h4 fw-bold mb-1">Sign in</h1>
        <p class="text-secondary small mb-4">Authorized users only (admin, investigation officers, family members).</p>
        <?php if ($error): ?>
          <div class="alert alert-danger"><?= e($error) ?></div>
        <?php endif; ?>
        <form method="post" autocomplete="off">
          <?= csrf_field() ?>
          <div class="mb-3">
            <label class="form-label" for="username">Username</label>
            <input class="form-control" id="username" name="username" required autofocus>
          </div>
          <div class="mb-3">
            <label class="form-label" for="password">Password</label>
            <input class="form-control" id="password" name="password" type="password" required>
          </div>
          <button class="btn btn-primary w-100" type="submit">Sign in</button>
        </form>
      </div>
    </div>
    <p class="small text-secondary mt-3">
      Default first-run account: <code>admin / Admin@12345</code> - change it immediately
      under Admin &gt; Users.
    </p>
  </div>
</div>
<?php page_footer(); ?>
