export interface PermissionSet {
  fire_detection: boolean;
  camera_discovery: boolean;
  live_monitoring: boolean;
  push_notifications: boolean;
  email_notifications: boolean;
  event_recording: boolean;
  evidence_snapshots: boolean;
}

export interface CameraLimit {
  max_cameras: number;
  max_agents: number;
}

export interface SubscriptionInfo {
  plan_name: string;
  status: string;
  license_key: string;
  monthly_price_usd: number;
  starts_at: string;
  expires_at: string | null;
}

export interface User {
  id: number;
  email: string;
  full_name: string;
  company_name: string;
  role: 'admin' | 'user' | string;
  status: 'active' | 'suspended' | 'disabled' | 'locked' | string;
  email_verified?: boolean;
  last_login_at: string | null;
  created_at: string;
  camera_limit: CameraLimit | null;
  camera_count: number;
  permissions: PermissionSet | null;
  subscription: SubscriptionInfo | null;
}

export interface Camera {
  id: number;
  owner_id: number;
  agent_id: number | null;
  name: string;
  location: string;
  camera_type: 'rtsp' | 'onvif' | 'usb' | 'webcam' | 'wifi_rtsp' | 'http_mjpeg' | 'video_file';
  display_source: string;
  ip_address: string | null;
  port: number | null;
  device_index: number | null;
  has_credentials: boolean;
  connection_status: string;
  ai_active: boolean;
  monitoring_desired: boolean;
  alarm_muted: boolean;
  confidence_threshold: number | null;
  target_fps: number | null;
  last_frame_at: string | null;
  last_inference_at: string | null;
  last_error: string | null;
  detection_state: string;
  latest_confidence: number | null;
  latest_label: string | null;
  created_at: string;
}

export interface DiscoveredCamera {
  name: string;
  connection_type: string;
  ip_address: string | null;
  port: number | null;
  device_index: number | null;
  suggested_url: string | null;
  status: string;
  source: string;
  requires_credentials: boolean;
  notes: string;
}

export interface CameraAgent {
  id: number;
  owner_id: number;
  agent_uid: string;
  name: string;
  hostname: string;
  os_info: string;
  version: string;
  api_key_prefix: string;
  status: string;
  is_revoked: boolean;
  last_heartbeat_at: string | null;
  metrics_json: Record<string, unknown> | null;
  discovered_devices_json: unknown[] | null;
  created_at: string;
}

export interface DetectionEvent {
  id: number;
  owner_id: number;
  camera_id: number;
  camera_name: string;
  camera_location: string;
  status: 'detected' | 'confirmed' | 'cleared' | string;
  label: string;
  confidence: number;
  peak_confidence: number;
  consecutive_hits: number;
  bboxes_json: Array<{ label: string; confidence: number; bbox: number[] }> | null;
  snapshot_filename: string | null;
  model_name: string;
  acknowledged: boolean;
  acknowledged_at: string | null;
  notes: string;
  detected_at: string;
  confirmed_at: string | null;
  cleared_at: string | null;
}

export interface NotificationItem {
  id: number;
  owner_id: number;
  event_id: number | null;
  channel: string;
  recipient: string;
  title: string;
  body: string;
  status: string;
  attempts: number;
  last_error: string | null;
  read: boolean;
  created_at: string;
  sent_at: string | null;
}

export interface AuditLog {
  id: number;
  admin_id: number | null;
  admin_email: string;
  target_user_id: number | null;
  target_user_email: string;
  action: string;
  previous_value: Record<string, unknown> | null;
  new_value: Record<string, unknown> | null;
  ip_address: string;
  created_at: string;
}
