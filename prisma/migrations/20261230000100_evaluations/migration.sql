ALTER TABLE "appointments" ADD COLUMN "call_sid" TEXT;
CREATE INDEX "appointments_call_sid_idx" ON "appointments" ("call_sid");
ALTER TABLE "call_logs" ADD COLUMN "evaluation_trace" TEXT;
CREATE TABLE "evaluations" (
    "id" SERIAL PRIMARY KEY,
    "call_sid" TEXT NOT NULL,
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "status" TEXT NOT NULL DEFAULT 'pending',
    "attempts" INTEGER NOT NULL DEFAULT 0,
    "lease" TIMESTAMP(3),
    "report" TEXT
);
CREATE UNIQUE INDEX "evaluations_call_sid_key" ON "evaluations" ("call_sid");
CREATE INDEX "evaluations_status_created_at_idx" ON "evaluations" ("status", "created_at");
