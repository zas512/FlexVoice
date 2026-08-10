"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api";
import { CallAnalytics, DashboardStats } from "@/lib/types";
import { formatDuration, titleCase } from "@/lib/format";
import { Badge, Card, CardHeader, EmptyState, ErrorBanner, Spinner, statusTone } from "@/components/ui";

function StatCard({ label, value, sub, icon }: { label: string; value: string; sub?: string; icon: React.ReactNode }) {
  return (
    <Card className="p-5">
      <div className="flex items-start justify-between">
        <div>
          <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</p>
          <p className="mt-2 text-3xl font-semibold text-slate-900">{value}</p>
          {sub ? <p className="mt-1 text-xs text-slate-400">{sub}</p> : null}
        </div>
        <div className="rounded-lg bg-brand-50 p-2.5 text-brand-600">{icon}</div>
      </div>
    </Card>
  );
}

const EMPTY_STATS: DashboardStats = {
  calls_today: 0,
  appointments_booked_today: 0,
  new_customers_today: 0,
  active_calls: 0,
  average_call_duration: 0,
  success_rate: 0,
};

export default function DashboardPage() {
  const [stats, setStats] = useState<DashboardStats>(EMPTY_STATS);
  const [analytics, setAnalytics] = useState<CallAnalytics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [s, a] = await Promise.all([api.getStats(), api.getCallAnalytics("24h")]);
      setStats(s);
      setAnalytics(a);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) return <Spinner label="Loading dashboard…" />;
  if (error) return <ErrorBanner message={error} />;

  const maxHour = Math.max(1, ...Object.values(analytics?.hourly_distribution ?? {}));
  const outcomeTotal = Object.values(analytics?.outcomes ?? {}).reduce((a, b) => a + b, 0);

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-slate-900">Dashboard</h1>
        <p className="mt-1 text-sm text-slate-500">Live overview of your voice agent</p>
      </header>

      {/* Stat cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        <StatCard
          label="Calls today"
          value={String(stats.calls_today)}
          icon={<PhoneIcon />}
        />
        <StatCard
          label="Appointments"
          value={String(stats.appointments_booked_today)}
          sub="booked today"
          icon={<CalendarIcon />}
        />
        <StatCard
          label="New customers"
          value={String(stats.new_customers_today)}
          sub="today"
          icon={<UsersIcon />}
        />
        <StatCard
          label="Active calls"
          value={String(stats.active_calls)}
          icon={<PulseIcon />}
        />
        <StatCard
          label="Avg duration"
          value={formatDuration(Math.round(stats.average_call_duration))}
          sub="per call today"
          icon={<ClockIcon />}
        />
        <StatCard
          label="Success rate"
          value={`${stats.success_rate}%`}
          sub="last 24h"
          icon={<TargetIcon />}
        />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Calls by hour */}
        <Card className="lg:col-span-2">
          <CardHeader title="Calls by hour" subtitle="Last 24 hours" />
          {analytics && Object.keys(analytics.hourly_distribution).length > 0 ? (
            <div className="px-6 py-5">
              <div className="flex h-40 items-end gap-1.5">
                {Object.entries(analytics.hourly_distribution).map(([hour, count]) => (
                  <div
                    key={hour}
                    className="group relative flex flex-1 flex-col items-center gap-1"
                    title={`${hour}:00 — ${count} call${count === 1 ? "" : "s"}`}
                  >
                    <span className="text-[10px] text-slate-400 opacity-0 transition-opacity group-hover:opacity-100">
                      {count}
                    </span>
                    <div
                      className="w-full rounded-t bg-brand-500 transition-colors group-hover:bg-brand-600"
                      style={{ height: `${Math.max(3, (count / maxHour) * 100)}%` }}
                    />
                  </div>
                ))}
              </div>
              <div className="mt-2 flex justify-between border-t border-slate-100 pt-2">
                <span className="text-[10px] text-slate-400">00:00</span>
                <span className="text-[10px] text-slate-400">12:00</span>
                <span className="text-[10px] text-slate-400">23:00</span>
              </div>
            </div>
          ) : (
            <EmptyState title="No calls in the last 24 hours" description="Calls will appear here as they come in." />
          )}
        </Card>

        {/* Outcomes */}
        <Card>
          <CardHeader title="Outcomes" subtitle={`${outcomeTotal} calls in last 24h`} />
          {analytics && outcomeTotal > 0 ? (
            <ul className="divide-y divide-slate-100 px-2 py-1">
              {Object.entries(analytics.outcomes).map(([outcome, count]) => (
                <li key={outcome} className="flex items-center justify-between px-4 py-3">
                  <span className="text-sm text-slate-700">
                    <Badge tone={statusTone(outcome)}>{titleCase(outcome)}</Badge>
                  </span>
                  <span className="text-sm font-medium text-slate-900">
                    {count} <span className="text-xs font-normal text-slate-400">({Math.round((count / outcomeTotal) * 100)}%)</span>
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title="No outcomes yet" description="Business outcomes will be tracked here." />
          )}
        </Card>
      </div>
    </div>
  );
}

// --- Inline icons --------------------------------------------------------------
function PhoneIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-5 w-5">
      <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6A19.79 19.79 0 0 1 2.12 4.18 2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.13.96.36 1.9.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.91.34 1.85.57 2.81.7A2 2 0 0 1 22 16.92Z" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
function CalendarIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-5 w-5">
      <rect x="3" y="4" width="18" height="18" rx="2" />
      <path d="M16 2v4M8 2v4M3 10h18" strokeLinecap="round" />
    </svg>
  );
}
function UsersIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-5 w-5">
      <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM23 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
function PulseIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-5 w-5">
      <path d="M22 12h-4l-3 9L9 3l-3 9H2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
function ClockIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-5 w-5">
      <circle cx="12" cy="12" r="10" />
      <path d="M12 6v6l4 2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
function TargetIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-5 w-5">
      <circle cx="12" cy="12" r="10" />
      <circle cx="12" cy="12" r="6" />
      <circle cx="12" cy="12" r="2" />
    </svg>
  );
}
