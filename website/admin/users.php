<?php
/**
 * FindTrack AI - admin user management (create, deactivate, reset password, roles).
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN);

$pdo = db();

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $action = $_POST['action'] ?? '';
    if ($action === 'create') {
        $username = trim($_POST['username'] ?? '');
        $email = trim($_POST['email'] ?? '');
        $fullName = trim($_POST['full_name'] ?? '');
        $password = $_POST['password'] ?? '';
        $roles = $_POST['roles'] ?? [];
        if ($username === '' || $email === '' || $fullName === '' || strlen($password) < 8) {
            flash('danger', 'All fields are required and the password must be at least 8 characters.');
        } elseif (!filter_var($email, FILTER_VALIDATE_EMAIL)) {
            flash('danger', 'Invalid email address.');
        } else {
            try {
                $pdo->prepare('INSERT INTO users (username, email, full_name, password_hash) VALUES (?, ?, ?, ?)')
                    ->execute([$username, $email, $fullName, password_hash($password, PASSWORD_DEFAULT)]);
                $newId = (int)$pdo->lastInsertId();
                $roleStmt = $pdo->prepare(
                    'INSERT INTO user_roles (user_id, role_id) SELECT ?, id FROM roles WHERE name = ?'
                );
                foreach ((array)$roles as $roleName) {
                    if (in_array($roleName, [ROLE_ADMIN, ROLE_INVESTIGATION, ROLE_FAMILY], true)) {
                        $roleStmt->execute([$newId, $roleName]);
                    }
                }
                audit_log(current_user_id(), 'USER_CREATE', 'user', $username, ['roles' => $roles]);
                flash('success', "User {$username} created.");
            } catch (Throwable $e) {
                flash('danger', 'Create failed (username or email already used?): ' . $e->getMessage());
            }
        }
    } elseif ($action === 'toggle') {
        $uid = (int)($_POST['user_id'] ?? 0);
        if ($uid === current_user_id()) {
            flash('warning', 'You cannot deactivate your own account.');
        } elseif ($uid > 0) {
            $pdo->prepare('UPDATE users SET is_active = 1 - is_active WHERE id = ?')->execute([$uid]);
            audit_log(current_user_id(), 'USER_TOGGLE', 'user', (string)$uid, []);
            flash('success', 'User status updated.');
        }
    } elseif ($action === 'reset_password') {
        $uid = (int)($_POST['user_id'] ?? 0);
        $new = $_POST['new_password'] ?? '';
        if ($uid > 0 && strlen($new) >= 8) {
            $pdo->prepare('UPDATE users SET password_hash = ? WHERE id = ?')
                ->execute([password_hash($new, PASSWORD_DEFAULT), $uid]);
            audit_log(current_user_id(), 'USER_PASSWORD_RESET', 'user', (string)$uid, []);
            flash('success', 'Password reset.');
        } else {
            flash('danger', 'New password must be at least 8 characters.');
        }
    }
    redirect(url('admin/users.php'));
}

$users = $pdo->query(
    'SELECT u.*, GROUP_CONCAT(r.name ORDER BY r.name) AS roles
     FROM users u LEFT JOIN user_roles ur ON ur.user_id = u.id LEFT JOIN roles r ON r.id = ur.role_id
     GROUP BY u.id ORDER BY u.created_at DESC'
)->fetchAll();

page_header('Users', 'admin-users');
?>
<div class="d-flex justify-content-between align-items-center mb-3">
  <h1 class="h3 fw-bold mb-0">Users &amp; roles</h1>
</div>
<div class="row g-4">
  <div class="col-lg-4">
    <div class="card shadow-sm">
      <div class="card-header fw-semibold">Create user</div>
      <div class="card-body">
        <form method="post">
          <?= csrf_field() ?><input type="hidden" name="action" value="create">
          <div class="mb-2"><label class="form-label">Username *</label><input class="form-control" name="username" required></div>
          <div class="mb-2"><label class="form-label">Full name *</label><input class="form-control" name="full_name" required></div>
          <div class="mb-2"><label class="form-label">Email *</label><input class="form-control" type="email" name="email" required></div>
          <div class="mb-2"><label class="form-label">Password * (min 8 chars)</label><input class="form-control" type="password" name="password" required minlength="8"></div>
          <div class="mb-3">
            <label class="form-label d-block">Roles</label>
            <div class="form-check"><input class="form-check-input" type="checkbox" name="roles[]" value="ADMIN" id="r1"><label class="form-check-label" for="r1">Admin</label></div>
            <div class="form-check"><input class="form-check-input" type="checkbox" name="roles[]" value="INVESTIGATION_OFFICER" id="r2" checked><label class="form-check-label" for="r2">Investigation officer</label></div>
            <div class="form-check"><input class="form-check-input" type="checkbox" name="roles[]" value="FAMILY_MEMBER" id="r3"><label class="form-check-label" for="r3">Family member</label></div>
          </div>
          <button class="btn btn-primary w-100">Create user</button>
        </form>
      </div>
    </div>
  </div>
  <div class="col-lg-8">
    <div class="card shadow-sm">
      <div class="card-header fw-semibold">All users</div>
      <div class="table-responsive">
        <table class="table table-sm align-middle mb-0">
          <thead><tr><th>User</th><th>Roles</th><th>Active</th><th>Last login</th><th>Actions</th></tr></thead>
          <tbody>
          <?php foreach ($users as $u): ?>
            <tr>
              <td>
                <strong><?= e($u['full_name']) ?></strong><br>
                <span class="small text-secondary"><?= e($u['username']) ?> | <?= e($u['email']) ?></span>
              </td>
              <td class="small"><?= e($u['roles'] ?: '-') ?></td>
              <td><?= ((int)$u['is_active']) ? '<span class="badge bg-success">Active</span>' : '<span class="badge bg-secondary">Disabled</span>' ?></td>
              <td class="small text-secondary"><?= e($u['last_login_at'] ?? 'never') ?></td>
              <td style="min-width:230px">
                <form class="d-inline" method="post"><?= csrf_field() ?>
                  <input type="hidden" name="action" value="toggle">
                  <input type="hidden" name="user_id" value="<?= (int)$u['id'] ?>">
                  <button class="btn btn-sm btn-outline-<?= ((int)$u['is_active']) ? 'danger' : 'success' ?>">
                    <?= ((int)$u['is_active']) ? 'Disable' : 'Enable' ?>
                  </button>
                </form>
                <form class="d-inline-flex gap-1" method="post"><?= csrf_field() ?>
                  <input type="hidden" name="action" value="reset_password">
                  <input type="hidden" name="user_id" value="<?= (int)$u['id'] ?>">
                  <input class="form-control form-control-sm" type="password" name="new_password" placeholder="New password" minlength="8" required style="width:130px">
                  <button class="btn btn-sm btn-outline-secondary">Reset</button>
                </form>
              </td>
            </tr>
          <?php endforeach; ?>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</div>
<?php page_footer(); ?>
