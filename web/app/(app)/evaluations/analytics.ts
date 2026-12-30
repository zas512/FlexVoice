import type { EvaluationJob, EvaluationReport } from "@/lib/types";

export type Call = EvaluationJob & { report: EvaluationReport };
export function version(r: EvaluationReport) {
  return r.versions.map(v => [v.model, v.prompt, v.policy].join(" / ")).join(" → ") || "Unknown";
}

export function average(values: (number | null | undefined)[]) {
  const data = values.filter((v): v is number => v != null);
  return data.length ? data.reduce((a, b) => a + b, 0) / data.length : null;
}

export function percent(value: number | null) {
  return value == null ? "—" : Math.round(value) + "%";
}

// Keep the combined result separate so sampling never changes the rule trend.
export function quality(r: EvaluationReport) {
  const j = r.judge;
  if (!j || r.score == null) return null;
  const review = average([j.accuracy, j.intent_understanding, j.professionalism, j.relevance, j.resolution]);
  return review == null ? null : (r.score + review) / 2;
}

export function metrics(calls: Call[]) {
  const reports = calls.map(c => c.report);
  const judges = reports.flatMap(r => r.judge ? [r.judge] : []);
  function rate(values: (boolean | null | undefined)[]) {
    const data = values.filter(v => v != null);
    return [percent(data.length ? data.filter(Boolean).length * 100 / data.length : null), data.length] as const;
  }
  return [
    ["Overall quality", percent(average(reports.map(quality))), reports.filter(r => quality(r) != null).length],
    ["Rule score", percent(average(reports.map(r => r.score))), reports.filter(r => r.score != null).length],
    ["Booking success", ...rate(reports.map(r => r.checks["Booking recorded"]))],
    ["Task completion", ...rate(reports.map(r => r.checks["Task completed"]))],
    ["Guardrail compliance", ...rate(reports.map(r => r.compliant))],
    ["Confirmed writes", ...rate(reports.map(r => r.checks["Explicit confirmation"]))],
    ["Staff callbacks", ...rate(reports.map(r => r.callback))],
    ["Mean turns", average(reports.map(r => r.turns))?.toFixed(1) ?? "—", reports.length],
    ["Resolution quality", percent(average(judges.map(j => j.resolution))), judges.length],
    ["Answer accuracy", percent(average(judges.map(j => j.accuracy))), judges.filter(j => j.accuracy != null).length],
    ["Hallucination rate", ...rate(judges.map(j => j.hallucination))],
    ["Positive sentiment", ...rate(judges.map(j => j.sentiment === "unknown" ? null : j.sentiment === "positive"))],
  ] as const;
}

export function groups<T>(items: T[], key: (item: T) => string) {
  const map = new Map<string, T[]>();
  for (const item of items) {
    const name = key(item);
    if (!map.has(name)) map.set(name, []);
    map.get(name)?.push(item);
  }
  return [...map.entries()];
}

export function exportCsv(calls: Call[]) {
  const rows = [
    ["Call SID", "Completed UTC", "Overall quality", "Rule score", "Outcome", "Turns", "Appointment IDs", "Callback", "Compliance", "Failed checks", "Interventions", "Agent / prompt / policy", "Judge status", "Judge model", "Accuracy", "Hallucination", "Sentiment"],
    ...calls.map(({sid, date, report: r}) => [
      sid, date, quality(r), r.score, r.outcome, r.turns, r.appointments.join(" "), r.callback, r.compliant,
      r.findings.map(f => f.check).join(", "), r.events.map(e => e.reason).join(", "), version(r),
      r.judge_status, r.judge_model, r.judge?.accuracy, r.judge?.hallucination, r.judge?.sentiment,
    ]),
  ];
  const csv = rows.map(row => row.map(value => {
    const text = String(value ?? "").replace(/^\s*[=+@-]/, match => "'" + match);
    return '"' + text.replaceAll('"', '""') + '"';
  }).join(",")).join("\r\n");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  link.download = "flexvoice-evaluations.csv";
  link.click();
  URL.revokeObjectURL(link.href);
}
