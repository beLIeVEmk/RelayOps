import { useEffect, useState } from "react";
import { StatusBadge } from "../components/StatusBadge";
import { analyticsApi, eventsApi, incidentsApi } from "../services/api";
import type { AnalyticsOverview, DeliveryTrendPoint, EventItem, IncidentItem } from "../types/api";

export function OverviewPage() {
  const [period, setPeriod] = useState("24h");
  const [overview, setOverview] = useState<AnalyticsOverview | null>(null);
  const [trends, setTrends] = useState<DeliveryTrendPoint[]>([]);
  const [events, setEvents] = useState<EventItem[]>([]);
  const [incidents, setIncidents] = useState<IncidentItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      analyticsApi.overview(period),
      analyticsApi.trends("7d", "1d"),
      eventsApi.list("", 1),
      incidentsApi.list("open", 1),
    ])
      .then(([ov, tr, ev, inc]) => {
        setOverview(ov.data);
        setTrends(tr.data);
        setEvents(ev.data.slice(0, 5));
        setIncidents(inc.data.slice(0, 5));
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load dashboard"));
  }, [period]);

  const maxTrend = Math.max(1, ...trends.map((t) => t.successful + t.failed));

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold text-slate-900">Overview</h1>
        <select
          value={period}
          onChange={(e) => setPeriod(e.target.value)}
          className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
        >
          <option value="24h">Last 24 hours</option>
          <option value="7d">Last 7 days</option>
          <option value="30d">Last 30 days</option>
        </select>
      </div>

      {error && <div className="rounded-md bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}

      {overview && (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <MetricCard label="Total Events" value={overview.total_events} />
          <MetricCard label="Success Rate" value={`${overview.success_rate}%`} />
          <MetricCard label="Failed Deliveries" value={overview.failed_deliveries} />
          <MetricCard label="Open Incidents" value={overview.open_incidents} />
          <MetricCard label="Active Endpoints" value={overview.active_endpoints} />
          <MetricCard label="Pending Deliveries" value={overview.pending_deliveries} />
          <MetricCard label="Avg Latency" value={`${overview.average_latency_ms} ms`} />
          <MetricCard label="Total Deliveries" value={overview.total_deliveries} />
        </div>
      )}

      <section className="rounded-lg border border-slate-200 bg-white p-5">
        <h2 className="mb-3 text-sm font-semibold text-slate-800">7-Day Delivery Trends</h2>
        {trends.length === 0 ? (
          <p className="text-sm text-slate-500">No completed deliveries in this range yet.</p>
        ) : (
          <div className="space-y-2">
            {trends.map((point) => (
              <div key={point.date} className="flex items-center gap-3 text-xs">
                <span className="w-24 text-slate-500">{point.date}</span>
                <div className="flex h-4 flex-1 overflow-hidden rounded bg-slate-100">
                  <div
                    className="bg-emerald-500"
                    style={{ width: `${(point.successful / maxTrend) * 100}%` }}
                  />
                  <div
                    className="bg-rose-500"
                    style={{ width: `${(point.failed / maxTrend) * 100}%` }}
                  />
                </div>
                <span className="w-28 text-right text-slate-600">
                  {point.successful} ok / {point.failed} err
                </span>
              </div>
            ))}
          </div>
        )}
      </section>

      <div className="grid gap-6 md:grid-cols-2">
        <section className="rounded-lg border border-slate-200 bg-white p-5">
          <h2 className="mb-3 text-sm font-semibold text-slate-800">Recent Events</h2>
          {events.length === 0 ? (
            <p className="text-sm text-slate-500">No events published yet.</p>
          ) : (
            <ul className="divide-y divide-slate-100 text-sm">
              {events.map((ev) => (
                <li key={ev.event_id} className="flex items-center justify-between py-2">
                  <span className="font-mono text-xs text-slate-800">{ev.event_type}</span>
                  <span className="text-xs text-slate-500">{ev.matched_endpoints} endpoints</span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="rounded-lg border border-slate-200 bg-white p-5">
          <h2 className="mb-3 text-sm font-semibold text-slate-800">Open Incidents</h2>
          {incidents.length === 0 ? (
            <p className="text-sm text-slate-500">No open incidents.</p>
          ) : (
            <ul className="divide-y divide-slate-100 text-sm">
              {incidents.map((inc) => (
                <li key={inc.incident_id} className="flex items-center justify-between py-2">
                  <div>
                    <div className="font-medium text-slate-800">{inc.endpoint_name}</div>
                    <div className="text-xs text-slate-500">{inc.failure_count} failures</div>
                  </div>
                  <StatusBadge status={inc.status} />
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}

function MetricCard({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4">
      <div className="text-xs text-slate-500">{label}</div>
      <div className="mt-1 text-2xl font-semibold text-slate-900">{value}</div>
    </div>
  );
}
