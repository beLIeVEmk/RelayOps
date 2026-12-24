import { useEffect, useState } from "react";
import { useAuth } from "../context/AuthContext";
import { settingsApi } from "../services/api";
import type { NotificationSettings } from "../types/api";

export function SettingsPage() {
  const { user, logout } = useAuth();
  const [prefs, setPrefs] = useState<NotificationSettings | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    settingsApi
      .getNotifications()
      .then((res) => setPrefs(res.data))
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load settings"));
  }, []);

  async function togglePref(key: "failure_alerts" | "dlq_alerts" | "recovery_alerts") {
    if (!prefs) return;
    setError(null);
    setMessage(null);
    try {
      const nextVal = !prefs[key];
      const res = await settingsApi.updateNotifications({ [key]: nextVal });
      setPrefs({ ...prefs, ...res.data });
      setMessage("Notification preferences saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update settings");
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-semibold text-slate-900">Settings</h1>

      {error && <div className="rounded-md bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}
      {message && <div className="rounded-md bg-emerald-50 p-3 text-sm text-emerald-800">{message}</div>}

      <section className="rounded-lg border border-slate-200 bg-white p-5">
        <h2 className="text-sm font-semibold text-slate-800">Account</h2>
        <div className="mt-2 text-sm text-slate-600">
          <div>Name: {user?.name}</div>
          <div>Email: {user?.email}</div>
        </div>
        <button
          onClick={logout}
          className="mt-4 rounded-md border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
        >
          Logout
        </button>
      </section>

      {prefs && (
        <section className="rounded-lg border border-slate-200 bg-white p-5">
          <h2 className="mb-3 text-sm font-semibold text-slate-800">Email Alerts</h2>
          <div className="space-y-3 text-sm">
            <label className="flex items-center justify-between">
              <span>Repeated Endpoint Failure Alerts</span>
              <input
                type="checkbox"
                checked={prefs.failure_alerts}
                onChange={() => togglePref("failure_alerts")}
              />
            </label>
            <label className="flex items-center justify-between">
              <span>Dead Letter Queue (DLQ) Alerts</span>
              <input
                type="checkbox"
                checked={prefs.dlq_alerts}
                onChange={() => togglePref("dlq_alerts")}
              />
            </label>
            <label className="flex items-center justify-between">
              <span>Endpoint Recovery Alerts</span>
              <input
                type="checkbox"
                checked={prefs.recovery_alerts}
                onChange={() => togglePref("recovery_alerts")}
              />
            </label>
          </div>
        </section>
      )}
    </div>
  );
}
