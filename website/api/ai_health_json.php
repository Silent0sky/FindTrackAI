<?php
/**
 * FindTrack AI - AJAX: AI service health for dashboard widgets (admin only).
 */
require_once __DIR__ . '/../config/bootstrap.php';
require_role(ROLE_ADMIN);
header('Content-Type: application/json');
echo json_encode(ai_health(5));
