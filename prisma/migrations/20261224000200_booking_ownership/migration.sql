ALTER TABLE "appointments" ADD COLUMN "booking_name" TEXT, ADD COLUMN "calling_number" TEXT;
ALTER TABLE "call_logs" ADD COLUMN "callback_pending" BOOLEAN NOT NULL DEFAULT FALSE;
UPDATE "call_logs" SET "callback_pending" = TRUE WHERE "outcome" = 'staff_callback';
