export interface PaginationMeta {
  page: number;
  limit: number;
  total: number;
}

export interface ApiResponse<T> {
  success: boolean;
  message?: string;
  data: T;
  pagination?: PaginationMeta;
  error?: {
    code: string;
    message: string;
  };
}

export interface UserProfile {
  id: string;
  name: string;
  email: string;
  created_at?: string;
}

export interface LoginPayload {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserProfile;
}

export interface EndpointItem {
  endpoint_id: string;
  name: string;
  url: string;
  event_types: string[];
  active: boolean;
  health_status: string;
  created_at: string;
  signing_secret?: string;
}

export interface EventItem {
  event_id: string;
  event_type: string;
  status: string;
  matched_endpoints: number;
  created_at: string;
}

export interface EventDetail extends EventItem {
  payload: Record<string, unknown>;
  deliveries: { delivery_id: string; endpoint_id: string; status: string }[];
}

export interface DeliveryItem {
  delivery_id: string;
  event_id: string;
  endpoint_id: string;
  event_type: string;
  status: string;
  attempt_count: number;
  next_retry_at: string | null;
  created_at: string;
}

export interface DeliveryAttempt {
  attempt_number: number;
  status: string;
  http_status: number | null;
  error: string | null;
  duration_ms: number;
  created_at: string;
}

export interface DeliveryDetail {
  delivery_id: string;
  event_id: string;
  endpoint_id: string;
  status: string;
  attempt_count: number;
  attempts: DeliveryAttempt[];
  next_retry_at: string | null;
}

export interface IncidentItem {
  incident_id: string;
  endpoint_id: string;
  endpoint_name: string;
  title: string;
  status: string;
  failure_count: number;
  created_at: string;
}

export interface IncidentDetail {
  incident_id: string;
  endpoint_id: string;
  title: string;
  status: string;
  failure_count: number;
  last_error: string | null;
  created_at: string;
  resolved_at: string | null;
}

export interface AnalyticsOverview {
  total_events: number;
  total_deliveries: number;
  successful_deliveries: number;
  failed_deliveries: number;
  pending_deliveries: number;
  success_rate: number;
  average_latency_ms: number;
  open_incidents: number;
  active_endpoints: number;
}

export interface DeliveryTrendPoint {
  date: string;
  successful: number;
  failed: number;
}

export interface NotificationSettings {
  email?: string;
  failure_alerts: boolean;
  dlq_alerts: boolean;
  recovery_alerts: boolean;
}
