// Typed fetch wrapper for the FlexVoice admin API.
// Attaches the stored bearer token and normalizes errors into ApiError.

import type {
  Appointment,
  CallAnalytics,
  CallLogEntry,
  DashboardStats,
  Settings,
  Guardrails,
  GuardrailEvent,
  EvaluationBatch,
  VoicesResponse,
} from "./types";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export const TOKEN_KEY = "flexvoice_token";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

function authHeaders(options: RequestInit = {}): Record<string, string> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string>),
  };
  if (typeof window !== "undefined") {
    const token = localStorage.getItem(TOKEN_KEY);
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  return headers;
}

async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: authHeaders(options),
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      detail = Array.isArray(body.detail)
        ? body.detail.map((issue: {msg: string}) => issue.msg).join(" ")
        : typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      // Non-JSON error body — keep the status text.
    }
    throw new ApiError(res.status, detail);
  }
  const contentType = res.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    return (await res.json()) as T;
  }
  return (await res.text()) as unknown as T;
}

// Raw fetch for binary responses (e.g. TTS synthesis returns mp3 bytes).
async function apiFetchBlob(path: string, options: RequestInit = {}): Promise<Blob> {
  const res = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: authHeaders(options),
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : detail;
    } catch {
      // ignore
    }
    throw new ApiError(res.status, detail);
  }
  return res.blob();
}

export const api = {
  login: (username: string, password: string) =>
    apiFetch<{ access_token: string; token_type: string }>("/api/admin/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  evaluations: (start: string, end: string) =>
    apiFetch<EvaluationBatch>("/api/admin/evaluations?" + new URLSearchParams({ start, end })),
  evaluationTranscript: (id: number) =>
    apiFetch<{ transcript: string | null }>("/api/admin/evaluations/" + id),
  runScenarios: () =>
    apiFetch<{ name: string; passed: boolean }[]>("/api/admin/evaluations/scenarios", { method: "POST" }),
  guardrailEvents: () => apiFetch<GuardrailEvent[]>("/api/admin/guardrails/events"),
  saveGuardrails: (data: Guardrails) =>
    apiFetch<Guardrails>("/api/admin/guardrails", {
      method: "PUT",
      body: JSON.stringify(data),
    }),
  getSettings: () => apiFetch<Settings>("/api/admin/settings"),
  updateSettings: (data: Partial<Settings>) =>
    apiFetch<Settings>("/api/admin/settings", {
      method: "PUT",
      body: JSON.stringify(data),
    }),
  getVoices: () => apiFetch<VoicesResponse>("/api/admin/voices"),
  synthesize: (body: {
    text: string;
    voice_id?: string;
    model_id?: string;
    stability?: number;
    similarity_boost?: number;
  }) =>
    apiFetchBlob("/api/admin/voices/synthesize", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getStats: () => apiFetch<DashboardStats>("/api/admin/stats"),
  getCalls: (dateFrom?: string, dateTo?: string) => {
    const params = new URLSearchParams();
    if (dateFrom) params.set("date_from", dateFrom);
    if (dateTo) params.set("date_to", dateTo);
    const qs = params.toString();
    return apiFetch<CallLogEntry[]>(`/api/admin/calls${qs ? `?${qs}` : ""}`);
  },
  getCallAnalytics: (period: string = "24h") =>
    apiFetch<CallAnalytics>(`/api/admin/analytics/calls?period=${period}`),
  getCallbacks: () => apiFetch<{id: number; phone: string; reason: string}[]>("/api/admin/callbacks"),
  completeCallback: (id: number) =>
    apiFetch<{id: number}>(`/api/admin/callbacks/${id}/complete`, {method: "POST"}),
  getAppointments: (status?: string) =>
    apiFetch<Appointment[]>(
      `/api/admin/appointments${status ? `?status=${status}` : ""}`
    ),
  retryCalendar: (id: number) =>
    apiFetch<{ id: number }>(`/api/admin/appointments/${id}/calendar-sync`, { method: "POST" }),
  updateAppointment: (id: number, status: string) =>
    apiFetch<{ id: number; status: string }>(`/api/admin/appointments/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
};
