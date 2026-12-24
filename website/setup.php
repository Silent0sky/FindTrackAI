<?php
/**
 * FindTrack AI - first-run setup guard.
 * Creates the default admin account only when the users table is EMPTY
 * (the seed SQL normally creates it). Self-locking afterwards.
 */
require_once __DIR__ . '/config/bootstrap.php';

if (!db_schema_ready()) {
    http_response_code(503);
    exit('Schema not found. Import C:\FindTrackAI\database\findtrack.sql first (install.bat does this).');
}

$hasUsers = (bool)db()->query('SELECT 1 FROM users LIMIT 1')->fetch();
page_header('Setup', 'setup', true);
?>
<div class="row justify-content-center mt-5">
  <div class="col-lg-6">
    <div class="card shadow-sm">
      <div class="card-header fw-semibold">FindTrack AI setup</div>
      <div class="card-body">
        <?php if ($hasUsers): ?>
          <div class="alert alert-success mb-0">
            Setup is complete: at least one user account already exists. This page is now inert.
            <a href="<?= url('login.php') ?>">Go to sign in &rarr;</a>
          </div>
        <?php else: ?>
          <p class="small text-secondary">No users exist yet. Create the first administrator:</p>
          <?php
          if ($_SERVER['REQUEST_METHOD'] === 'POST') {
              try {
                  csrf_validate();
                  $username = trim($_POST['username'] ?? '');
                  $email = trim($_POST['email'] ?? '');
                  $fullName = trim($_POST['full_name'] ?? '');
                  $password = $_POST['password'] ?? '';
                  if ($username === '' || $email === '' || $fullName === '' || strlen($password) < 8) {
                      throw new InvalidArgumentException('All fields required; password min 8 characters.');
                  }
                  db()->prepare('INSERT INTO users (username, email, full_name, password_hash) VALUES (?, ?, ?, ?)')
                      ->execute([$username, $email, $fullName, password_hash($password, PASSWORD_DEFAULT)]);
                  $uid = (int)db()->lastInsertId();
                  db()->prepare('INSERT INTO user_roles (user_id, role_id) SELECT ?, id FROM roles WHERE name = "ADMIN"')
                      ->execute([$uid]);
                  flash('success', 'Administrator created. Sign in now.');
                  redirect(url('login.php'));
              } catch (Throwable $e) {
                  echo '<div class="alert alert-danger">' . e($e->getMessage()) . '</div>';
              }
          }
          ?>
          <form method="post">
            <?= csrf_field() ?>
            <div class="mb-2"><label class="form-label">Username</label><input class="form-control" name="username" required></div>
            <div class="mb-2"><label class="form-label">Full name</label><input class="form-control" name="full_name" required></div>
            <div class="mb-2"><label class="form-label">Email</label><input class="form-control" type="email" name="email" required></div>
            <div class="mb-3"><label class="form-label">Password (min 8 chars)</label><input class="form-control" type="password" name="password" minlength="8" required></div>
            <button class="btn btn-primary w-100">Create administrator</button>
          </form>
        <?php endif; ?>
      </div>
    </div>
  </div>
</div>
<?php page_footer(); ?>
