import { useEffect, useState } from "react";
import { StatusBadge } from "../components/StatusBadge";
import { incidentsApi } from "../services/api";
import type { IncidentDetail, IncidentItem } from "../types/api";

export function IncidentsPage() {
  const [incidents, setIncidents] = useState<IncidentItem[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [selected, setSelected] = useState<IncidentDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadIncidents(status = statusFilter) {
    try {
      const res = await incidentsApi.list(status);
      setIncidents(res.data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load incidents");
    }
  }

  useEffect(() => {
    loadIncidents("");
  }, []);

  async function openDetail(id: string) {
    try {
      const res = await incidentsApi.get(id);
      setSelected(res.data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load incident");
    }
  }

  async function handleResolve(id: string) {
    setError(null);
    try {
      await incidentsApi.resolve(id);
      await loadIncidents();
      if (selected?.incident_id === id) {
        await openDetail(id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Resolve failed");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold text-slate-900">Incidents</h1>
        <select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            loadIncidents(e.target.value);
          }}
          className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
        >
          <option value="">All</option>
          <option value="open">Open</option>
          <option value="resolved">Resolved</option>
        </select>
      </div>

      {error && <div className="rounded-md bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}

      <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs text-slate-500">
            <tr>
              <th className="px-4 py-3">Endpoint</th>
              <th className="px-4 py-3">Title</th>
              <th className="px-4 py-3">Failures</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {incidents.map((inc) => (
              <tr key={inc.incident_id}>
                <td className="px-4 py-3 font-medium text-slate-900">{inc.endpoint_name}</td>
                <td className="px-4 py-3 text-slate-700">{inc.title}</td>
                <td className="px-4 py-3 text-slate-700">{inc.failure_count}</td>
                <td className="px-4 py-3">
                  <StatusBadge status={inc.status} />
                </td>
                <td className="space-x-3 px-4 py-3 text-right text-xs">
                  <button
                    onClick={() => openDetail(inc.incident_id)}
                    className="font-medium text-sky-700 hover:underline"
                  >
                    Details
                  </button>
                  {inc.status === "open" && (
                    <button
                      onClick={() => handleResolve(inc.incident_id)}
                      className="font-medium text-emerald-700 hover:underline"
                    >
                      Resolve
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {incidents.length === 0 && (
              <tr>
                <td colSpan={5} className="px-4 py-6 text-center text-slate-500">
                  No incidents found.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {selected && (
        <section className="rounded-lg border border-slate-200 bg-white p-5 text-sm">
          <div className="mb-2 flex items-center justify-between">
            <h2 className="font-semibold text-slate-900">Incident {selected.incident_id}</h2>
            <button onClick={() => setSelected(null)} className="text-xs text-slate-500">
              Close
            </button>
          </div>
          <p className="text-slate-600">
            <strong>Last Error:</strong> {selected.last_error ?? "None"}
          </p>
          <p className="mt-1 text-slate-600">
            <strong>Resolved At:</strong> {selected.resolved_at ?? "Still open"}
          </p>
        </section>
      )}
    </div>
  );
}
