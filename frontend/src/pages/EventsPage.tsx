import { useEffect, useState, type FormEvent } from "react";
import { StatusBadge } from "../components/StatusBadge";
import { eventsApi } from "../services/api";
import type { EventDetail, EventItem } from "../types/api";

export function EventsPage() {
  const [events, setEvents] = useState<EventItem[]>([]);
  const [filterType, setFilterType] = useState("");
  const [selected, setSelected] = useState<EventDetail | null>(null);
  const [newEventType, setNewEventType] = useState("order.created");
  const [newPayload, setNewPayload] = useState('{"order_id":"ORD101","amount":2500}');
  const [message, setMessage] = useState<{ text: string; tone: "warn" | "info" } | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadEvents(eventType = filterType) {
    try {
      const res = await eventsApi.list(eventType);
      setEvents(res.data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load events");
    }
  }

  useEffect(() => {
    loadEvents("");
  }, []);

  async function handlePublish(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setMessage(null);
    try {
      const parsed = JSON.parse(newPayload) as Record<string, unknown>;
      const res = await eventsApi.publish(newEventType, parsed);
      const count = res.data.matched_endpoints;
      if (count === 0) {
        setMessage({
          tone: "warn",
          text: `Event saved, but no active endpoints match "${res.data.event_type}". Nothing was queued for delivery.`,
        });
      } else {
        setMessage({
          tone: "info",
          text: `Event accepted and queued for ${count} matching endpoint${count === 1 ? "" : "s"}.`,
        });
      }
      await loadEvents();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to publish event");
    }
  }

  async function openDetail(id: string) {
    try {
      const res = await eventsApi.get(id);
      setSelected(res.data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load event details");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold text-slate-900">Events</h1>
        <div className="flex gap-2">
          <input
            type="text"
            placeholder="Filter by event_type..."
            value={filterType}
            onChange={(e) => setFilterType(e.target.value)}
            className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
          />
          <button
            onClick={() => loadEvents(filterType)}
            className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm hover:bg-slate-100"
          >
            Filter
          </button>
        </div>
      </div>

      {error && <div className="rounded-md bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}
      {message && (
        <div
          className={`rounded-md p-3 text-sm ${
            message.tone === "warn"
              ? "border border-amber-300 bg-amber-50 text-amber-900"
              : "bg-sky-50 text-sky-800"
          }`}
        >
          {message.text}
        </div>
      )}

      <form
        onSubmit={handlePublish}
        className="grid gap-3 rounded-lg border border-slate-200 bg-white p-4 sm:grid-cols-4"
      >
        <input
          type="text"
          required
          value={newEventType}
          onChange={(e) => setNewEventType(e.target.value)}
          className="rounded-md border border-slate-300 px-3 py-2 text-sm"
          placeholder="order.created"
        />
        <input
          type="text"
          required
          value={newPayload}
          onChange={(e) => setNewPayload(e.target.value)}
          className="rounded-md border border-slate-300 px-3 py-2 font-mono text-xs sm:col-span-2"
        />
        <button
          type="submit"
          className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
        >
          Publish Event
        </button>
      </form>

      <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs text-slate-500">
            <tr>
              <th className="px-4 py-3">Event Type</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Matched Endpoints</th>
              <th className="px-4 py-3">Created</th>
              <th className="px-4 py-3 text-right">Details</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {events.map((ev) => (
              <tr key={ev.event_id}>
                <td className="px-4 py-3 font-mono text-xs text-slate-900">{ev.event_type}</td>
                <td className="px-4 py-3">
                  <StatusBadge status={ev.status} />
                </td>
                <td className="px-4 py-3 text-slate-600">{ev.matched_endpoints}</td>
                <td className="px-4 py-3 text-xs text-slate-500">{ev.created_at}</td>
                <td className="px-4 py-3 text-right">
                  <button
                    onClick={() => openDetail(ev.event_id)}
                    className="text-xs font-medium text-sky-700 hover:underline"
                  >
                    Inspect
                  </button>
                </td>
              </tr>
            ))}
            {events.length === 0 && (
              <tr>
                <td colSpan={5} className="px-4 py-6 text-center text-slate-500">
                  No events found.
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
              Event {selected.event_id} ({selected.event_type})
            </h2>
            <button onClick={() => setSelected(null)} className="text-xs text-slate-500">
              Close
            </button>
          </div>
          <pre className="overflow-x-auto rounded bg-slate-900 p-3 text-xs text-slate-100">
            {JSON.stringify(selected.payload, null, 2)}
          </pre>
          <div className="mt-4 text-xs text-slate-600">
            <strong>Deliveries:</strong>{" "}
            {selected.deliveries.length === 0
              ? "None (no active endpoints matched this event type)"
              : selected.deliveries.map((d) => `${d.delivery_id} (${d.status})`).join(", ")}
          </div>
        </section>
      )}
    </div>
  );
}
