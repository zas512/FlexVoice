// TypeScript types mirroring the /api/admin response shapes.

export interface Guardrails {
  bookings: boolean;
  questions: boolean;
  status: boolean;
  contacts: boolean;
  callbacks: boolean;
  callback_on_unknown: boolean;
  max_minutes: number;
  max_turns: number;
  max_failures: number;
  restricted_phrases: string[];
}

export interface GuardrailEvent {
  id: number;
  created_at: string;
  call_sid: string;
  decision: string;
  reason: string;
}

export interface Settings {
  guardrails?: Guardrails;
  weekly_hours: Record<string, string>;
  services: Record<string, number>;
  agent_name: string | null;
  greeting: string | null;
  company_name: string | null;
  company_hours: string | null;
  company_address: string | null;
  company_phone: string | null;
  company_timezone: string | null;
  elevenlabs_voice_id: string | null;
  elevenlabs_voice_name: string | null;
  elevenlabs_model: string | null;
  elevenlabs_stability: number | null;
  elevenlabs_similarity: number | null;
  llm_model: string | null;
  agent_instructions: string | null;
}

export interface Voice {
  voice_id: string;
  name: string;
  labels?: Record<string, string>;
  preview_url?: string | null;
  settings?: {
    stability?: number | null;
    similarity_boost?: number | null;
  } | null;
}

export interface VoicesResponse {
  voices: Voice[];
  message?: string;
}

export interface DashboardStats {
  calls_today: number;
  appointments_booked_today: number;
  new_customers_today: number;
  active_calls: number;
  average_call_duration: number;
  success_rate: number;
}

export interface CallLogEntry {
  id: number;
  call_sid: string | null;
  caller_number: string | null;
  duration: number | null;
  outcome: string | null;
  transcript?: string | null;
  summary?: string | null;
  created_at: string | null;
}

interface AppointmentCustomer {
  name: string | null;
  phone: string | null;
  email: string | null;
}

export interface Appointment {
  id: number;
  appointment_type: string | null;
  vehicle_make: string | null;
  vehicle_model: string | null;
  vehicle_year: string | null;
  preferred_date: string | null;
  preferred_time: string | null;
  status: string | null;
  google_event_id: string | null;
  duration_minutes: number;
  calendar_sync: string;
  created_at: string | null;
  customer: AppointmentCustomer | null;
}

export interface CallAnalytics {
  period: string;
  total_calls: number;
  hourly_distribution: Record<string, number>;
  outcomes: Record<string, number>;
  avg_duration: number;
}

export type AppointmentStatus =
  | "scheduled"
  | "confirmed"
  | "cancelled"
  | "completed";

export interface EvaluationReport {
  score: number | null;
  checks: Record<string, boolean>;
  compliant: boolean | null;
  findings: { check: string; recommendation: string }[];
  turns: number;
  appointments: number[];
  callback: boolean;
  events: { decision: string; reason: string }[];
  intents: string[];
  versions: { model: string; prompt: string; policy: string }[];
  duration: number | null;
  outcome: string;
  judge_status: string;
  judge_model?: string;
  judge: null | {
    relevance: number;
    accuracy: number | null;
    professionalism: number;
    intent_understanding: number;
    resolution: number;
    repetitive: boolean;
    hallucination: boolean | null;
    sentiment: string;
    finding: string;
    recommendation: string;
  };
}

export interface EvaluationJob {
  id: number;
  sid: string;
  date: string;
  status: string;
  report: EvaluationReport | null;
}

export interface EvaluationBatch {
  jobs: EvaluationJob[];
  sample: number;
  truncated: boolean;
}
