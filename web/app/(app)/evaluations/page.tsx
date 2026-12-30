"use client";

import { useEffect, useState } from "react";
import { Badge, Button, Card, CardHeader, ErrorBanner, Field, Input, Select, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import type { EvaluationBatch } from "@/lib/types";
import { average, exportCsv, groups, metrics, percent, quality, version, type Call } from "./analytics";

function Counts({ title, values }: { title: string; values: string[] }) {
  const buckets = groups(values, v => v).sort((a, b) => b[1].length - a[1].length);
  return (
    <Card>
      <CardHeader title={title} subtitle={values.length + " total"} />
      <div className="space-y-3 p-5 text-sm">
        {!values.length && <p className="text-slate-500">None recorded in this selection.</p>}
        {buckets.map(([name, items]) => (
          <div key={name}>
            <div className="mb-1 flex justify-between"><span className="capitalize">{name.replaceAll("_", " ")}</span><b>{items.length}</b></div>
            <div className="rounded bg-slate-100"><div className="h-1.5 rounded bg-brand-500" style={{width: items.length / values.length * 100 + "%"}} /></div>
          </div>
        ))}
      </div>
    </Card>
  );
}

function Details({ call }: { call: Call }) {
  const [text, setText] = useState("Loading transcript…");
  useEffect(() => {
    let active = true;
    api.evaluationTranscript(call.id).then(data => {
      if (active) setText(data.transcript || "Transcript unavailable");
    }).catch(() => { if (active) setText("Could not load transcript."); });
    return () => { active = false; };
  }, [call.id]);
  const r = call.report;
  const j = r.judge;
  return (
    <div className="grid gap-5 bg-slate-50 p-5 text-sm lg:grid-cols-2">
      <div className="space-y-3">
        <p className="break-all text-xs text-slate-500">{call.sid} · {version(r)}</p>
        <p>{r.turns} turns · {r.duration ?? "—"} sec · {r.outcome} · {r.callback ? "Callback requested" : "No callback"}</p>
        <p>Booking references · {r.appointments.join(", ") || "None"}</p>
        {Object.entries(r.checks).map(([name, ok]) => (
          <div key={name} className="flex justify-between">{name}<Badge tone={ok ? "green" : "red"}>{ok ? "Pass" : "Fail"}</Badge></div>
        ))}
        {r.findings.map(f => <p className="text-amber-900" key={f.check}>{f.recommendation}</p>)}
        {r.events.map((e,i) => <p key={i} className="capitalize">{e.decision} · {e.reason.replaceAll("_"," ")}</p>)}
        <h3 className="border-t pt-3 font-semibold">Gemini review · {r.judge_status} {r.judge_model}</h3>
        {j && <>
          <p>Overall quality {percent(quality(r))} · Rule score {percent(r.score)}</p>
          <p>Accuracy {percent(j.accuracy)} · Relevance {percent(j.relevance)} · Professionalism {percent(j.professionalism)} · Intent {percent(j.intent_understanding)} · Resolution {percent(j.resolution)}</p>
          <p>Sentiment {j.sentiment} · Repetition {j.repetitive ? "flagged" : "clear"} · Hallucination {j.hallucination == null ? "unknown" : j.hallucination ? "flagged" : "clear"}</p>
          <p>{j.finding}</p><p>{j.recommendation}</p>
        </>}
      </div>
      <div><h3 className="mb-2 font-semibold">Call transcript</h3><p className="max-h-96 overflow-auto whitespace-pre-wrap break-words leading-7">{text}</p></div>
    </div>
  );
}

function Scenarios() {
  const [results, setResults] = useState<Awaited<ReturnType<typeof api.runScenarios>>>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function run() {
    setBusy(true);
    setError("");
    setResults([]);
    try { setResults(await api.runScenarios()); }
    catch (err) { setError(err instanceof Error ? err.message : "Scenario run failed"); }
    finally { setBusy(false); }
  }
  return (
    <Card>
      <CardHeader title="Conversation test suite" subtitle="Fixed offline scenarios with simulated callers and model replies. No calls or bookings are created."
        action={<Button loading={busy} onClick={run}>Run scenarios</Button>} />
      {error && <ErrorBanner message={error} />}
      {!!results.length && <div className="divide-y px-6 py-3 text-sm">
        <p className="pb-3 font-semibold">{results.filter(r => r.passed).length} of {results.length} passed</p>
        {results.map(r => <div className="flex justify-between py-3" key={r.name}>{r.name}<Badge tone={r.passed ? "green" : "red"}>{r.passed ? "Pass" : "Fail"}</Badge></div>)}
      </div>}
    </Card>
  );
}

const today = (ago = 0) => new Date(Date.now() - ago * 86400000).toISOString().slice(0,10);

export default function Evaluations() {
  const [start, setStart] = useState(() => today(29));
  const [end, setEnd] = useState(() => today());
  const [filter, setFilter] = useState("all");
  const [batch, setBatch] = useState<EvaluationBatch>();
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [open, setOpen] = useState<number>();
  const [limit, setLimit] = useState(20);
  useEffect(() => {
    let active = true;
    setBatch(undefined);
    setError("");
    if (start && end) {
      api.evaluations(start, end).then(data => { if (active) setBatch(data); })
        .catch(err => { if (active) setError(err.message); });
    } else setError("Enter both dates.");
    return () => { active = false; };
  }, [start, end, refresh]);

  const jobs = batch?.jobs ?? [];
  const calls = jobs.filter((job): job is Call => {
    const r = job.report;
    if (!r) return false;
    if (filter === "low") return r.score != null && r.score < 80;
    if (filter === "high") return r.score != null && r.score >= 80;
    if (filter === "failed") return !!r.findings.length;
    if (filter === "events") return !!r.events.length;
    return true;
  });
  const days = groups(calls, c => c.date.slice(0,10)).reverse();
  const versions = groups(calls, c => version(c.report));
  const pending = jobs.filter(j => ["pending","running"].includes(j.status)).length;
  const failed = jobs.filter(j => j.status === "failed").length;
  return (
    <div className="mx-auto max-w-7xl space-y-6 text-slate-900">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div><h1 className="text-2xl font-semibold">AI Evaluations</h1>
          <p className="mt-1 text-sm text-slate-500">Post-call checks and optional Gemini reviews</p>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => setRefresh(n => n+1)}>Refresh</Button>
          <Button disabled={!calls.length} onClick={() => exportCsv(calls)}>Export CSV</Button>
        </div>
      </header>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="From (UTC)"><Input type="date" value={start} onChange={e => setStart(e.target.value)}/></Field>
        <Field label="Through (UTC)"><Input type="date" value={end} onChange={e => setEnd(e.target.value)}/></Field>
        <Field label="Review"><Select value={filter} onChange={e => setFilter(e.target.value)}>
          <option value="all">All reports</option><option value="low">Score below 80%</option>
          <option value="high">Score 80% or higher</option><option value="failed">Failed checks</option>
          <option value="events">Guardrail events</option>
        </Select></Field>
      </div>
      {error ? <ErrorBanner message={error}/> : !batch ? <Spinner label="Loading evaluations…" /> : <>
        <p className="text-sm text-slate-600">{calls.length} matching reports · {pending} processing · {failed} failed jobs · Gemini sampling {batch.sample}% {batch.truncated && "· Latest 1,000 jobs only. Narrow the dates for older results."}</p>
        {!calls.length ? <Card><div className="p-8 text-center">
          <h2 className="font-semibold">No matching reports</h2>
          <p className="mt-2 text-sm text-slate-500">Complete a call with at least one turn and refresh, or change the filters. You can also run the offline suite below.</p>
        </div></Card> : <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
            {metrics(calls).map(([name,value,count]) => <Card key={name} className="p-4">
              <p className="text-sm text-slate-600">{name}</p><p className="my-1 text-2xl font-semibold tabular-nums">{value}</p>
              <p className="text-xs text-slate-500">{count} eligible {count === 1 ? "call" : "calls"}</p>
            </Card>)}
          </div>
          <p className="text-xs text-slate-500">Overall quality gives equal weight to the rule score and the mean Gemini review. Only calls with both scores qualify. A dash means no eligible data.</p>
          <Card>
            <CardHeader title="Daily rule score" subtitle="Mean share of passing checks per call, by completion day in UTC. Unscored calls are excluded." />
            <div className="flex gap-2 overflow-x-auto p-5 text-xs">
              {days.map(([day,items]) => {
                const mean = average(items.map(c => c.report.score));
                return <div key={day} className="flex min-w-14 flex-1 flex-col items-center gap-2" title={day + " · " + items.length + " calls"}>
                  <span>{percent(mean)}</span><div className="flex h-24 w-7 items-end rounded bg-slate-100">
                    <div className="w-full rounded bg-brand-500" style={{height:(mean ?? 0)+"%"}}/>
                  </div><span>{day.slice(5)}</span></div>;
              })}
            </div>
          </Card>
          <div className="grid gap-4 lg:grid-cols-2">
            <Counts title="Failed checks" values={calls.flatMap(c => c.report.findings.map(f => f.check))}/>
            <Counts title="Guardrail events" values={calls.flatMap(c => c.report.events.map(e => e.decision + " · " + e.reason))}/>
          </div>
          <Card>
            <CardHeader title="Version comparison" subtitle="Agent model / prompt / policy. Arrows indicate changes during a call." />
            {versions.map(([name,items]) => <div key={name} className="flex flex-wrap justify-between gap-2 border-b px-6 py-3 text-sm">
              <span className="break-all font-mono text-xs">{name}</span>
              <span>{items.length} calls · {percent(average(items.map(c => c.report.score)))} mean score</span>
            </div>)}
          </Card>
          <Card>
            <CardHeader title="Call evaluations" subtitle="Select a call to review checks, recommendations and the transcript."/>
            {calls.slice(0,limit).map(c => <div key={c.id} className="border-b">
              <button type="button" aria-expanded={open === c.id} onClick={() => setOpen(open === c.id ? undefined : c.id)}
                className="flex w-full flex-wrap items-center justify-between gap-3 px-6 py-4 text-left text-sm hover:bg-slate-50">
                <span>{new Date(c.date).toLocaleString()} <span className="text-slate-500">· …{c.sid.slice(-8)}</span></span>
                <span className="capitalize">{c.report.intents.join(", ").replaceAll("_"," ") || "Other"} · {c.report.turns} turns</span>
                <span><Badge tone={c.report.score == null ? "slate" : c.report.score < 80 ? "amber" : "green"}>{percent(c.report.score)}</Badge> {open === c.id ? "Close" : "Review"}</span>
              </button>
              {open === c.id && <Details call={c}/>}
            </div>)}
            {limit < calls.length && <Button variant="ghost" onClick={() => setLimit(limit+20)}>Show more</Button>}
          </Card>
        </>}
      </>}
      <Scenarios/>
    </div>
  );
}
