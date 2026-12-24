"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { CallLogEntry } from "@/lib/types";
import { formatDateTime, formatDuration, formatPhone, titleCase } from "@/lib/format";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  Spinner,
  statusTone,
} from "@/components/ui";

export default function CallsPage() {
  const [callbacks, setCallbacks] = useState<Awaited<ReturnType<typeof api.getCallbacks>>>([]);
  const [calls, setCalls] = useState<CallLogEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [active, setActive] = useState<CallLogEntry | null>(null);

  const load = useCallback(async (from: string, to: string) => {
    setLoading(true);
    setError(null);
    try {
      const [rows, pending] = await Promise.all([api.getCalls(from || undefined, to || undefined), api.getCallbacks()]);
      setCallbacks(pending);
      setCalls(rows);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load calls");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(dateFrom, dateTo);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function applyFilters(e: React.FormEvent) {
    e.preventDefault();
    void load(dateFrom, dateTo);
  }

  const totalDuration = useMemo(
    () => calls.reduce((sum, c) => sum + (c.duration ?? 0), 0),
    [calls]
  );

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-slate-900">Call Logs</h1>
        <p className="mt-1 text-sm text-slate-500">Recent calls with transcript review</p>
      </header>

      {callbacks.length > 0 && (
        <Card>
          <CardHeader title="Requested callbacks" />
          {callbacks.map(request => (
            <div key={request.id} className="flex items-center justify-between gap-4 px-6 py-3">
              <div><strong>{request.phone}</strong><p>{request.reason}</p></div>
              <Button size="sm" onClick={async () => {
                try {
                  await api.completeCallback(request.id);
                  await load(dateFrom, dateTo);
                } catch {
                  setError("Could not complete the callback.");
                }
              }}>Mark handled</Button>
            </div>
          ))}
        </Card>
      )}
      <Card>
        <CardHeader
          title={`${calls.length} call${calls.length === 1 ? "" : "s"}`}
          subtitle={`${formatDuration(totalDuration)} total talk time`}
          action={
            <form onSubmit={applyFilters} className="flex items-end gap-3">
              <Field label="From">
                <Input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
              </Field>
              <Field label="To">
                <Input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
              </Field>
              <Button type="submit" size="sm" variant="secondary">
                Filter
              </Button>
            </form>
          }
        />
        {loading ? (
          <Spinner label="Loading calls…" />
        ) : error ? (
          <div className="p-6">
            <ErrorBanner message={error} />
          </div>
        ) : calls.length === 0 ? (
          <EmptyState
            title="No calls found"
            description="Calls will appear here as the voice agent answers them."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-100 text-xs uppercase tracking-wide text-slate-400">
                  <th className="px-6 py-3 font-medium">Caller</th>
                  <th className="px-6 py-3 font-medium">Time</th>
                  <th className="px-6 py-3 font-medium">Duration</th>
                  <th className="px-6 py-3 font-medium">Outcome</th>
                  <th className="px-6 py-3 text-right font-medium">Transcript</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {calls.map((call) => (
                  <tr key={call.id} className="hover:bg-slate-50">
                    <td className="px-6 py-3 font-medium text-slate-900">
                      {formatPhone(call.caller_number)}
                    </td>
                    <td className="px-6 py-3 text-slate-600">{formatDateTime(call.created_at)}</td>
                    <td className="px-6 py-3 text-slate-600">{formatDuration(call.duration)}</td>
                    <td className="px-6 py-3">
                      <Badge tone={statusTone(call.outcome)}>{titleCase(call.outcome)}</Badge>
                    </td>
                    <td className="px-6 py-3 text-right">
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => setActive(call)}
                        disabled={!call.transcript}
                      >
                        View
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Transcript drawer */}
      {active ? (
        <div className="fixed inset-0 z-40">
          <div className="absolute inset-0 bg-slate-900/40" onClick={() => setActive(null)} />
          <div className="absolute inset-y-0 right-0 flex w-full max-w-xl flex-col bg-white shadow-xl">
            <div className="flex items-start justify-between border-b border-slate-100 px-6 py-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  Call transcript
                </h2>
                <p className="mt-0.5 text-xs text-slate-500">
                  {formatPhone(active.caller_number)} · {formatDateTime(active.created_at)} ·{" "}
                  {formatDuration(active.duration)}
                </p>
              </div>
              <button
                onClick={() => setActive(null)}
                className="rounded-md p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
              >
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="h-5 w-5">
                  <path d="M18 6 6 18M6 6l12 12" strokeLinecap="round" />
                </svg>
              </button>
            </div>

            <div className="flex-1 space-y-4 overflow-y-auto px-6 py-5">
              {active.outcome ? (
                <div className="flex items-center gap-2 text-xs text-slate-500">
                  Outcome: <Badge tone={statusTone(active.outcome)}>{titleCase(active.outcome)}</Badge>
                </div>
              ) : null}
              {active.transcript ? (
                <pre className="whitespace-pre-wrap rounded-lg bg-slate-50 p-4 font-sans text-sm leading-relaxed text-slate-700">
                  {active.transcript}
                </pre>
              ) : (
                <p className="text-sm text-slate-400">No transcript recorded for this call.</p>
              )}
              {active.summary ? (
                <div>
                  <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-400">
                    Summary
                  </h3>
                  <p className="text-sm leading-relaxed text-slate-600">{active.summary}</p>
                </div>
              ) : null}
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
