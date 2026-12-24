const STYLES: Record<string, string> = {
  healthy: "bg-emerald-100 text-emerald-800",
  success: "bg-emerald-100 text-emerald-800",
  resolved: "bg-emerald-100 text-emerald-800",
  accepted: "bg-sky-100 text-sky-800",
  queued: "bg-sky-100 text-sky-800",
  processing: "bg-indigo-100 text-indigo-800",
  degraded: "bg-amber-100 text-amber-800",
  retry_scheduled: "bg-amber-100 text-amber-800",
  unhealthy: "bg-rose-100 text-rose-800",
  dead: "bg-rose-100 text-rose-800",
  failed: "bg-rose-100 text-rose-800",
  open: "bg-rose-100 text-rose-800",
  inactive: "bg-slate-200 text-slate-600",
};

export function StatusBadge({ status }: { status: string }) {
  const cls = STYLES[status] ?? "bg-slate-100 text-slate-700";
  return (
    <span className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-medium ${cls}`}>
      {status}
    </span>
  );
}
