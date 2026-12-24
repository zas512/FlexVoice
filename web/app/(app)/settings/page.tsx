"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { Settings } from "@/lib/types";
import {
  Button,
  Card,
  CardHeader,
  ErrorBanner,
  Field,
  Input,
  Spinner,
  Textarea,
} from "@/components/ui";

const TIMEZONES = [
  "America/New_York",
  "America/Chicago",
  "America/Denver",
  "America/Los_Angeles",
  "America/Phoenix",
  "America/Anchorage",
  "America/Toronto",
  "America/Vancouver",
  "Europe/London",
  "Europe/Paris",
  "Europe/Berlin",
  "Australia/Sydney",
  "UTC",
];

const LLM_MODELS = ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"];

const EMPTY: Settings = {
  weekly_hours: {},
  services: {},
  agent_name: null,
  greeting: null,
  company_name: null,
  company_hours: null,
  company_address: null,
  company_phone: null,
  company_timezone: null,
  elevenlabs_voice_id: null,
  elevenlabs_voice_name: null,
  elevenlabs_model: null,
  elevenlabs_stability: null,
  elevenlabs_similarity: null,
  llm_model: null,
  agent_instructions: null,
};

export default function SettingsPage() {
  const [form, setForm] = useState<Settings>(EMPTY);
  const [loading, setLoading] = useState(true);
  const [serviceText, setServiceText] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const s = await api.getSettings();
      setForm(s);
      setServiceText(Object.entries(s.services).map(([name, minutes]) => name + " = " + minutes).join("\n"));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load settings");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  function set<K extends keyof Settings>(key: K, value: Settings[K]) {
    setForm((f) => ({ ...f, [key]: value }));
    setNotice(null);
  }

  async function save() {
    setSaving(true);
    setNotice(null);
    setError(null);
    try {
      const services: Record<string, number> = {};
      for (const line of serviceText.split("\n").filter((s) => s.trim())) {
        const match = line.match(/^(.+?)\s*=\s*(\d+)\s*$/);
        if (!match || Object.prototype.hasOwnProperty.call(services, match[1].trim())) {
          throw new Error("Enter each service once, for example Consultation = 30.");
        }
        services[match[1].trim()] = Number(match[2]);
      }
      const updated = await api.updateSettings({
        agent_name: form.agent_name ?? undefined,
        greeting: form.greeting ?? undefined,
        company_name: form.company_name ?? undefined,
        weekly_hours: form.weekly_hours,
        services,
        company_address: form.company_address ?? undefined,
        company_phone: form.company_phone ?? undefined,
        company_timezone: form.company_timezone ?? undefined,
        llm_model: form.llm_model ?? undefined,
        agent_instructions: form.agent_instructions ?? undefined,
      });
      setForm(updated);
      setNotice("Settings saved — the voice agent picks these up on its next call.");
      window.setTimeout(() => setNotice(null), 4000);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <Spinner label="Loading settings…" />;
  if (error && !form.agent_name && !form.company_name)
    return <ErrorBanner message={error} />;

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-slate-900">Settings</h1>
        <p className="mt-1 text-sm text-slate-500">
          Agent identity, company details, and instructions. Changes apply immediately.
        </p>
      </header>

      {error ? <ErrorBanner message={error} /> : null}
      {notice ? (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {notice}
        </div>
      ) : null}

      <Card>
        <CardHeader title="Agent identity" subtitle="Who the caller is talking to" />
        <div className="grid grid-cols-1 gap-5 px-6 py-5 sm:grid-cols-2">
          <Field label="Agent name">
            <Input
              value={form.agent_name ?? ""}
              onChange={(e) => set("agent_name", e.target.value)}
              placeholder="FlexVoice Agent"
            />
          </Field>
          <Field label="LLM model" hint="Powering the agent's responses">
            <Input
              list="llm-models"
              value={form.llm_model ?? ""}
              onChange={(e) => set("llm_model", e.target.value)}
            />
            <datalist id="llm-models">
              {LLM_MODELS.map((m) => (
                <option key={m} value={m} />
              ))}
            </datalist>
          </Field>
          <div className="sm:col-span-2">
            <Field label="Greeting" hint="First thing the caller hears. Leave blank to use the default.">
              <Textarea
                rows={2}
                value={form.greeting ?? ""}
                onChange={(e) => set("greeting", e.target.value)}
                placeholder="Hi, thanks for calling FlexVoice! How can I help you today?"
              />
            </Field>
          </div>
        </div>
      </Card>

      <Card>
        <CardHeader title="Company info" subtitle="Facts the agent can share about your business" />
        <div className="grid grid-cols-1 gap-5 px-6 py-5 sm:grid-cols-2">
          <Field label="Company name">
            <Input value={form.company_name ?? ""} onChange={(e) => set("company_name", e.target.value)} />
          </Field>
          <Field label="Phone">
            <Input value={form.company_phone ?? ""} onChange={(e) => set("company_phone", e.target.value)} />
          </Field>
          <div className="sm:col-span-2">
            <Field label="Weekly hours" hint="Use 24-hour intervals, such as 09:00-12:00,13:00-17:00. Leave closed days empty.">
              <div className="grid gap-2">
                {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map(day => (
                  <div key={day} className="flex items-center gap-3">
                    <span className="w-10">{day}</span>
                    <Input aria-label={day + " opening hours"} value={form.weekly_hours[day] ?? ""}
                      onChange={e => set("weekly_hours", {...form.weekly_hours, [day]: e.target.value})} />
                  </div>
                ))}
              </div>
            </Field>
            <Field label="Bookable services" hint="One service per line, in the form Consultation = 30 (minutes).">
              <Textarea rows={4} value={serviceText} onChange={e => setServiceText(e.target.value)} />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Address">
              <Input
                value={form.company_address ?? ""}
                onChange={(e) => set("company_address", e.target.value)}
              />
            </Field>
          </div>
          <Field label="Timezone" hint="Used for appointment scheduling and hours">
            <Input
              list="timezones"
              value={form.company_timezone ?? ""}
              onChange={(e) => set("company_timezone", e.target.value)}
            />
            <datalist id="timezones">
              {TIMEZONES.map((tz) => (
                <option key={tz} value={tz} />
              ))}
            </datalist>
          </Field>
        </div>
      </Card>

      <Card>
        <CardHeader
          title="Agent instructions"
          subtitle="Extra guidance the agent follows on every call"
        />
        <div className="px-6 py-5">
          <Field label="Instructions" hint="e.g. Always upsell the winter tire package; never share competitor pricing.">
            <Textarea
              rows={8}
              value={form.agent_instructions ?? ""}
              onChange={(e) => set("agent_instructions", e.target.value)}
              placeholder="Custom instructions for your voice agent…"
              className="font-mono text-xs"
            />
          </Field>
        </div>
      </Card>

      <div className="flex justify-end">
        <Button onClick={save} loading={saving}>
          Save settings
        </Button>
      </div>
    </div>
  );
}
