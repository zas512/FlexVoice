ALTER TABLE "appointments"
    ADD COLUMN "duration_minutes" INTEGER NOT NULL DEFAULT 60,
    ADD COLUMN "booking_key" TEXT,
    ADD COLUMN "booked_timezone" TEXT,
    ADD COLUMN "calendar_sync" TEXT NOT NULL DEFAULT 'disabled';
CREATE UNIQUE INDEX "appointments_booking_key_key" ON "appointments"("booking_key");
UPDATE "appointments" SET "calendar_sync" = 'synced' WHERE "google_event_id" IS NOT NULL;
ALTER TABLE "agent_settings" ADD COLUMN "weekly_hours" TEXT, ADD COLUMN "services" TEXT;
