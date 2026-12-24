<?php
/**
 * FindTrack AI - dashboard router (lands the user on their role's home page).
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_login();

if (has_role(ROLE_ADMIN)) {
    redirect(url('admin/index.php'));
}
if (has_role(ROLE_INVESTIGATION)) {
    redirect(url('investigation/index.php'));
}
if (has_role(ROLE_FAMILY)) {
    redirect(url('family/index.php'));
}
http_response_code(403);
exit('Your account has no role assigned. Ask the administrator to assign a role.');
