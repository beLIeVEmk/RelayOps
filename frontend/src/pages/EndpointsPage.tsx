import { useEffect, useState, type FormEvent } from "react";
import { StatusBadge } from "../components/StatusBadge";
import { endpointsApi } from "../services/api";
import type { EndpointItem } from "../types/api";

export function EndpointsPage() {
  const [endpoints, setEndpoints] = useState<EndpointItem[]>([]);
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [eventTypes, setEventTypes] = useState("order.created");
  const [oneTimeSecret, setOneTimeSecret] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadEndpoints() {
    try {
      const res = await endpointsApi.list();
      setEndpoints(res.data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load endpoints");
    }
  }

  useEffect(() => {
    loadEndpoints();
  }, []);

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setMessage(null);
    try {
      const types = eventTypes
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const res = await endpointsApi.create(name, url, types);
      setOneTimeSecret(res.data.signing_secret ?? null);
      setName("");
      setUrl("");
      setMessage("Endpoint registered. Copy your signing secret below—it is shown only once.");
      await loadEndpoints();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create endpoint");
    }
  }

  async function handleRotate(id: string) {
    setError(null);
    try {
      const res = await endpointsApi.rotateSecret(id);
      setOneTimeSecret(res.data.signing_secret);
      setMessage("Signing secret rotated. Copy the new secret below.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Rotate failed");
    }
  }

  async function handleTest(id: string) {
    setError(null);
    try {
      const res = await endpointsApi.sendTest(id);
      setMessage(`Test delivery queued (${res.data.delivery_id})`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to queue test event");
    }
  }

  async function handleDeactivate(id: string) {
    setError(null);
    try {
      await endpointsApi.deactivate(id);
      await loadEndpoints();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to deactivate");
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-semibold text-slate-900">Endpoints</h1>

      {error && <div className="rounded-md bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}
      {message && <div className="rounded-md bg-sky-50 p-3 text-sm text-sky-800">{message}</div>}

      {oneTimeSecret && (
        <div className="flex items-center justify-between rounded-md border border-amber-300 bg-amber-50 p-3 text-xs">
          <div>
            <span className="font-semibold text-amber-900">Signing Secret: </span>
            <code className="font-mono text-amber-950">{oneTimeSecret}</code>
          </div>
          <button
            onClick={() => navigator.clipboard.writeText(oneTimeSecret)}
            className="rounded border border-amber-400 bg-white px-2.5 py-1 font-medium text-amber-900 hover:bg-amber-100"
          >
            Copy
          </button>
        </div>
      )}

      <form
        onSubmit={handleCreate}
        className="grid gap-3 rounded-lg border border-slate-200 bg-white p-4 sm:grid-cols-4"
      >
        <input
          type="text"
          required
          placeholder="Service name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="rounded-md border border-slate-300 px-3 py-2 text-sm"
        />
        <input
          type="url"
          required
          placeholder="https://example.com/webhooks"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          className="rounded-md border border-slate-300 px-3 py-2 text-sm"
        />
        <input
          type="text"
          required
          placeholder="order.created, order.cancelled"
          value={eventTypes}
          onChange={(e) => setEventTypes(e.target.value)}
          className="rounded-md border border-slate-300 px-3 py-2 text-sm"
        />
        <button
          type="submit"
          className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
        >
          Add Endpoint
        </button>
      </form>

      <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs text-slate-500">
            <tr>
              <th className="px-4 py-3">Name</th>
              <th className="px-4 py-3">URL</th>
              <th className="px-4 py-3">Subscriptions</th>
              <th className="px-4 py-3">Health</th>
              <th className="px-4 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {endpoints.map((ep) => (
              <tr key={ep.endpoint_id}>
                <td className="px-4 py-3 font-medium text-slate-900">{ep.name}</td>
                <td className="px-4 py-3 font-mono text-xs text-slate-600">{ep.url}</td>
                <td className="px-4 py-3 text-xs text-slate-600">{ep.event_types.join(", ")}</td>
                <td className="px-4 py-3">
                  <StatusBadge status={ep.active ? ep.health_status : "inactive"} />
                </td>
                <td className="space-x-2 px-4 py-3 text-right text-xs">
                  {ep.active && (
                    <>
                      <button
                        onClick={() => handleTest(ep.endpoint_id)}
                        className="text-sky-700 hover:underline"
                      >
                        Test
                      </button>
                      <button
                        onClick={() => handleRotate(ep.endpoint_id)}
                        className="text-amber-700 hover:underline"
                      >
                        Rotate
                      </button>
                      <button
                        onClick={() => handleDeactivate(ep.endpoint_id)}
                        className="text-rose-700 hover:underline"
                      >
                        Deactivate
                      </button>
                    </>
                  )}
                </td>
              </tr>
            ))}
            {endpoints.length === 0 && (
              <tr>
                <td colSpan={5} className="px-4 py-6 text-center text-slate-500">
                  No endpoints registered yet.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
