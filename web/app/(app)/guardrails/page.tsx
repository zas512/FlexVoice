"use client";

import { useEffect, useState } from "react";
import { Button, Card, CardHeader, ErrorBanner, Field, Input, Spinner, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import type { GuardrailEvent, Guardrails } from "@/lib/types";

const permissions = [
  ["bookings", "New bookings and availability"],
  ["status", "Appointment status for the calling number"],
  ["questions", "Business questions answered from saved facts"],
  ["contacts", "Contact lookup and updates for the calling number"],
  ["callbacks", "Staff callbacks for changes, cancellations and requests for help"],
  ["callback_on_unknown", "Request a callback for unanswered business questions"],
] as const;

const limits = [
  ["max_minutes", "Call minutes", 60],
  ["max_turns", "Caller turns", 100],
  ["max_failures", "Consecutive failures", 10],
] as const;

function Events() {
  const [events, setEvents] = useState<GuardrailEvent[]>([]);
  const [error, setError] = useState(false);
  async function refresh() {
    try {
      setEvents(await api.guardrailEvents());
      setError(false);
    } catch {
      setError(true);
    }
  }
  useEffect(() => { void refresh(); }, []);
  return (
    <Card>
      <CardHeader title="Recent interventions" subtitle="Latest 50 events, shown in your local time"
        action={<Button variant="secondary" onClick={refresh}>Refresh</Button>} />
      <div className="divide-y divide-slate-100 px-6 py-3 text-sm">
        {error ? <ErrorBanner message="Unable to load events." /> : events.length === 0 ?
          <p className="py-3 text-slate-500">No interventions recorded yet.</p> :
          events.map(event => (
            <div key={event.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
              <div>
                <p className="font-medium capitalize">{event.reason.replaceAll("_", " ")}</p>
                <p className="text-xs text-slate-500">{new Date(event.created_at).toLocaleString()} · {event.call_sid}</p>
              </div>
              <span className="text-xs font-medium uppercase tracking-wide text-slate-600">{event.decision}</span>
            </div>
          ))}
      </div>
    </Card>
  );
}

export default function GuardrailsPage() {
  const [policy, setPolicy] = useState<Guardrails>();
  const [phrases, setPhrases] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    api.getSettings().then(({ guardrails }) => {
      if (!guardrails) throw new Error("Update the API and run the guardrails migration.");
      setPolicy(guardrails);
      setPhrases(guardrails.restricted_phrases.join("\n"));
    }).catch(err => setError(err.message));
  }, []);

  if (!policy) return error ? <ErrorBanner message={error} /> : <Spinner label="Loading guardrails…" />;

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-slate-900">Guardrails</h1>
        <p className="mt-1 text-sm text-slate-500">
          Changes apply on the next caller turn. Bookings and contact updates always require confirmation.
        </p>
      </header>
      <form className="space-y-6" onChange={() => setSaved(false)} onSubmit={async event => {
        event.preventDefault();
        setSaving(true);
        setError("");
        try {
          const updated = await api.saveGuardrails({
            ...policy, restricted_phrases: phrases.split("\n").map(p => p.trim()).filter(Boolean),
          });
          setPolicy(updated);
          setPhrases(updated.restricted_phrases.join("\n"));
          setSaved(true);
        } catch (err) {
          setError(err instanceof Error ? err.message : "Save failed");
        } finally {
          setSaving(false);
        }
      }}>
        <fieldset disabled={saving} className="space-y-6">
          <Card>
            <CardHeader title="Allowed requests" subtitle="Existing appointments can only be changed by staff." />
            <div className="divide-y divide-slate-100 px-6 py-2">
              {permissions.map(([key, label]) => {
                const disabled = key === "callback_on_unknown" && (!policy.callbacks || !policy.questions);
                return (
                  <label key={key} className="flex items-center gap-3 py-3 text-sm text-slate-700 has-[:disabled]:opacity-50">
                    <input type="checkbox" disabled={disabled} checked={!disabled && policy[key]}
                      onChange={e => setPolicy({ ...policy, [key]: e.target.checked })} />
                    {label}
                  </label>
                );
              })}
            </div>
          </Card>
          <Card>
            <CardHeader title="Call limits" subtitle="Silence, blocked requests and misunderstood replies count toward the failure limit." />
            <div className="grid gap-4 px-6 py-5 sm:grid-cols-3">
              {limits.map(([key, label, max]) => (
                <Field key={key} label={label}>
                  <Input type="number" required min={1} max={max} value={policy[key] || ""}
                    onChange={e => setPolicy({ ...policy, [key]: Number(e.target.value) })} />
                </Field>
              ))}
            </div>
          </Card>
          <Card>
            <CardHeader title="Restricted phrases" subtitle="Block specific words or phrases in speech and replies. Common payment details and instruction overrides are filtered automatically." />
            <div className="px-6 py-5">
              <Field label="One phrase per line, up to 50 phrases of 80 characters each">
                <Textarea rows={4} value={phrases} onChange={e => setPhrases(e.target.value)} />
              </Field>
            </div>
          </Card>
        </fieldset>
        {error && <ErrorBanner message={error} />}
        <div className="flex items-center justify-end gap-4">
          {saved && <span role="status" className="text-sm text-emerald-700">Guardrails saved</span>}
          <Button type="submit" loading={saving}>Save guardrails</Button>
        </div>
      </form>
      <Events />
    </div>
  );
}
