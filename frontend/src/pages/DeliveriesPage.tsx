import { useEffect, useState } from "react";
import { StatusBadge } from "../components/StatusBadge";
import { deliveriesApi } from "../services/api";
import type { DeliveryDetail, DeliveryItem } from "../types/api";

export function DeliveriesPage() {
  const [deliveries, setDeliveries] = useState<DeliveryItem[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [selected, setSelected] = useState<DeliveryDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadDeliveries(status = statusFilter) {
    try {
      const res = await deliveriesApi.list(status);
      setDeliveries(res.data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load deliveries");
    }
  }

  useEffect(() => {
    loadDeliveries("");
  }, []);

  async function openDetail(id: string) {
    try {
      const res = await deliveriesApi.get(id);
      setSelected(res.data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load delivery details");
    }
  }

  async function handleRetry(id: string) {
    setError(null);
    try {
      await deliveriesApi.retry(id);
      await loadDeliveries();
      if (selected?.delivery_id === id) {
        await openDetail(id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Manual retry failed");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold text-slate-900">Deliveries</h1>
        <select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            loadDeliveries(e.target.value);
          }}
          className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
        >
          <option value="">All statuses</option>
          <option value="queued">queued</option>
          <option value="processing">processing</option>
          <option value="retry_scheduled">retry_scheduled</option>
          <option value="success">success</option>
          <option value="dead">dead (DLQ)</option>
        </select>
      </div>

      {error && <div className="rounded-md bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}

      <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs text-slate-500">
            <tr>
              <th className="px-4 py-3">Delivery ID</th>
              <th className="px-4 py-3">Event Type</th>
              <th className="px-4 py-3">Attempts</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {deliveries.map((del) => (
              <tr key={del.delivery_id}>
                <td className="px-4 py-3 font-mono text-xs text-slate-800">{del.delivery_id}</td>
                <td className="px-4 py-3 font-mono text-xs text-slate-600">{del.event_type}</td>
                <td className="px-4 py-3 text-slate-700">{del.attempt_count}</td>
                <td className="px-4 py-3">
                  <StatusBadge status={del.status} />
                </td>
                <td className="space-x-3 px-4 py-3 text-right text-xs">
                  <button
                    onClick={() => openDetail(del.delivery_id)}
                    className="font-medium text-sky-700 hover:underline"
                  >
                    Attempts
                  </button>
                  {(del.status === "dead" || del.status === "retry_scheduled") && (
                    <button
                      onClick={() => handleRetry(del.delivery_id)}
                      className="font-medium text-amber-700 hover:underline"
                    >
                      Retry
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {deliveries.length === 0 && (
              <tr>
                <td colSpan={5} className="px-4 py-6 text-center text-slate-500">
                  No deliveries found.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {selected && (
        <section className="rounded-lg border border-slate-200 bg-white p-5">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900">
              Attempt History — {selected.delivery_id}
            </h2>
            <button onClick={() => setSelected(null)} className="text-xs text-slate-500">
              Close
            </button>
          </div>
          {selected.attempts.length === 0 ? (
            <p className="text-sm text-slate-500">No attempts recorded yet.</p>
          ) : (
            <ul className="divide-y divide-slate-100 text-xs">
              {selected.attempts.map((a) => (
                <li key={a.attempt_number} className="flex items-center justify-between py-2">
                  <span>
                    Attempt #{a.attempt_number} — HTTP {a.http_status ?? "N/A"} ({a.duration_ms} ms)
                    {a.error ? ` — ${a.error}` : ""}
                  </span>
                  <StatusBadge status={a.status} />
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}
