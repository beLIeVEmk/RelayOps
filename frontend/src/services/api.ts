import type {
  AnalyticsOverview,
  ApiResponse,
  DeliveryDetail,
  DeliveryItem,
  DeliveryTrendPoint,
  EndpointItem,
  EventDetail,
  EventItem,
  IncidentDetail,
  IncidentItem,
  LoginPayload,
  NotificationSettings,
  UserProfile,
} from "../types/api";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";
const TOKEN_KEY = "relayops_access_token";

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<ApiResponse<T>> {
  const token = getStoredToken();
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  const body = (await res.json()) as ApiResponse<T>;
  if (!res.ok || !body.success) {
    throw new Error(body.error?.message || `Request failed (${res.status})`);
  }
  return body;
}

export const authApi = {
  register: (name: string, email: string, password: string) =>
    apiRequest<{ user_id: string; name: string; email: string }>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ name, email, password }),
    }),
  login: (email: string, password: string) =>
    apiRequest<LoginPayload>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  me: () => apiRequest<UserProfile>("/auth/me"),
};

export const endpointsApi = {
  list: (page = 1, limit = 20) => apiRequest<EndpointItem[]>(`/endpoints?page=${page}&limit=${limit}`),
  create: (name: string, url: string, eventTypes: string[]) =>
    apiRequest<EndpointItem>("/endpoints", {
      method: "POST",
      body: JSON.stringify({ name, url, event_types: eventTypes }),
    }),
  deactivate: (id: string) => apiRequest<null>(`/endpoints/${id}`, { method: "DELETE" }),
  rotateSecret: (id: string) =>
    apiRequest<{ endpoint_id: string; signing_secret: string }>(`/endpoints/${id}/rotate-secret`, {
      method: "POST",
    }),
  sendTest: (id: string) =>
    apiRequest<{ event_id: string; delivery_id: string; status: string }>(`/endpoints/${id}/test`, {
      method: "POST",
      body: JSON.stringify({
        event_type: "relayops.test",
        payload: { message: "Testing webhook integration from RelayOps UI" },
      }),
    }),
};

export const eventsApi = {
  list: (eventType = "", page = 1) => {
    const params = new URLSearchParams({ page: String(page), limit: "20" });
    if (eventType.trim()) params.set("event_type", eventType.trim());
    return apiRequest<EventItem[]>(`/events?${params.toString()}`);
  },
  get: (id: string) => apiRequest<EventDetail>(`/events/${id}`),
  publish: (eventType: string, payload: Record<string, unknown>) =>
    apiRequest<EventItem>("/events", {
      method: "POST",
      body: JSON.stringify({ event_type: eventType, payload }),
    }),
};

export const deliveriesApi = {
  list: (status = "", page = 1) => {
    const params = new URLSearchParams({ page: String(page), limit: "20" });
    if (status) params.set("status", status);
    return apiRequest<DeliveryItem[]>(`/deliveries?${params.toString()}`);
  },
  get: (id: string) => apiRequest<DeliveryDetail>(`/deliveries/${id}`),
  retry: (id: string) =>
    apiRequest<{ delivery_id: string; status: string }>(`/deliveries/${id}/retry`, {
      method: "POST",
    }),
};

export const incidentsApi = {
  list: (status = "", page = 1) => {
    const params = new URLSearchParams({ page: String(page), limit: "20" });
    if (status) params.set("status", status);
    return apiRequest<IncidentItem[]>(`/incidents?${params.toString()}`);
  },
  get: (id: string) => apiRequest<IncidentDetail>(`/incidents/${id}`),
  resolve: (id: string) =>
    apiRequest<{ incident_id: string; status: string; resolved_at: string }>(
      `/incidents/${id}/resolve`,
      { method: "POST" }
    ),
};

export const analyticsApi = {
  overview: (period = "24h") => apiRequest<AnalyticsOverview>(`/analytics/overview?period=${period}`),
  trends: (period = "7d", interval = "1d") =>
    apiRequest<DeliveryTrendPoint[]>(`/analytics/delivery-trends?period=${period}&interval=${interval}`),
};

export const settingsApi = {
  getNotifications: () => apiRequest<NotificationSettings>("/settings/notifications"),
  updateNotifications: (prefs: Partial<NotificationSettings>) =>
    apiRequest<NotificationSettings>("/settings/notifications", {
      method: "PATCH",
      body: JSON.stringify(prefs),
    }),
};
