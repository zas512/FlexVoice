"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { Appointment, AppointmentStatus } from "@/lib/types";
import { formatDate, formatPhone, titleCase } from "@/lib/format";
import {
  Badge,
  Card,
  CardHeader,
  EmptyState,
  ErrorBanner,
  Select,
  Spinner,
  statusTone,
} from "@/components/ui";

const STATUSES: AppointmentStatus[] = [
  "scheduled",
  "confirmed",
  "cancelled",
  "completed",
];

export default function AppointmentsPage() {
  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [updatingId, setUpdatingId] = useState<number | null>(null);

  const load = useCallback(async (filter: string) => {
    setLoading(true);
    setError(null);
    try {
      const rows = await api.getAppointments(filter || undefined);
      setAppointments(rows);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load appointments");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(statusFilter);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function changeFilter(value: string) {
    setStatusFilter(value);
    void load(value);
  }

  async function changeStatus(appt: Appointment, status: AppointmentStatus) {
    setUpdatingId(appt.id);
    try {
      await api.updateAppointment(appt.id, status);
      await load(statusFilter);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update status");
    } finally {
      setUpdatingId(null);
    }
  }

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-slate-900">Appointments</h1>
        <p className="mt-1 text-sm text-slate-500">Appointments booked through the voice agent</p>
      </header>

      <Card>
        <CardHeader
          title={`${appointments.length} appointment${appointments.length === 1 ? "" : "s"}`}
          subtitle={statusFilter ? `Filtered by: ${titleCase(statusFilter)}` : "All statuses"}
          action={
            <Select value={statusFilter} onChange={(e) => changeFilter(e.target.value)} className="w-44">
              <option value="">All statuses</option>
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {titleCase(s)}
                </option>
              ))}
            </Select>
          }
        />
        {loading ? (
          <Spinner label="Loading appointments…" />
        ) : error ? (
          <div className="p-6">
            <ErrorBanner message={error} />
            <button onClick={() => load(statusFilter)}>Reload appointments</button>
          </div>
        ) : appointments.length === 0 ? (
          <EmptyState
            title="No appointments found"
            description="Booked appointments will appear here."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-100 text-xs uppercase tracking-wide text-slate-400">
                  <th className="px-6 py-3 font-medium">Customer</th>
                  <th className="px-6 py-3 font-medium">Type</th>
                  <th className="px-6 py-3 font-medium">Vehicle</th>
                  <th className="px-6 py-3 font-medium">Preferred</th>
                  <th className="px-6 py-3 font-medium">Booked</th>
                  <th className="px-6 py-3 font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {appointments.map((appt) => (
                  <tr key={appt.id} className="hover:bg-slate-50">
                    <td className="px-6 py-3">
                      <p className="font-medium text-slate-900">
                        {appt.customer?.name ?? "Unknown caller"}
                      </p>
                      <p className="text-xs text-slate-500">
                        {formatPhone(appt.customer?.phone ?? null)}
                      </p>
                    </td>
                    <td className="px-6 py-3 text-slate-600">
                      {titleCase(appt.appointment_type)} ({appt.duration_minutes} min)
                    </td>
                    <td className="px-6 py-3 text-slate-600">
                      {[appt.vehicle_year, appt.vehicle_make, appt.vehicle_model]
                        .filter(Boolean)
                        .join(" ") || "—"}
                    </td>
                    <td className="px-6 py-3 text-slate-600">
                      <div>
                        <p>{formatDate(appt.preferred_date)}</p>
                        {appt.preferred_time ? (
                          <p className="text-xs text-slate-400">{appt.preferred_time}</p>
                        ) : null}
                      </div>
                    </td>
                    <td className="px-6 py-3 text-slate-600">{formatDate(appt.created_at)}</td>
                    <td className="px-6 py-3">
                      <div className="flex items-center gap-2">
                        <Badge tone={statusTone(appt.status)}>{titleCase(appt.status)}</Badge>
                        <Select
                          value={appt.status ?? "scheduled"}
                          onChange={(e) => changeStatus(appt, e.target.value as AppointmentStatus)}
                          disabled={updatingId === appt.id || ["completed", "cancelled"].includes(appt.status ?? "")}
                          className="h-8 w-32 py-1 text-xs"
                        >
                          {STATUSES.map((s) => (
                            <option key={s} value={s}>
                              {titleCase(s)}
                            </option>
                          ))}
                        </Select>
                        {appt.calendar_sync === "pending" && (
                          <button className="text-sm underline" onClick={async () => {
                            try {
                              await api.retryCalendar(appt.id);
                              await load(statusFilter);
                            } catch (err) {
                              setError(err instanceof Error ? err.message : "Sync failed");
                            }
                          }}>Retry calendar sync</button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
