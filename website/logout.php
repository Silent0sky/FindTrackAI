<?php
/**
 * FindTrack AI - logout.
 */
require_once __DIR__ . '/config/bootstrap.php';
logout_user();
redirect(url('login.php'));
