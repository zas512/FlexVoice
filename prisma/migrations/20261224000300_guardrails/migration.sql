ALTER TABLE "agent_settings" ADD COLUMN "guardrails" TEXT;

CREATE TABLE "guardrail_events" (
    "id" SERIAL PRIMARY KEY,
    "call_sid" TEXT NOT NULL,
    "decision" TEXT NOT NULL,
    "reason" TEXT NOT NULL,
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP
);
