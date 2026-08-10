-- CreateTable
CREATE TABLE "customers" (
    "id" SERIAL NOT NULL,
    "name" TEXT NOT NULL,
    "phone" TEXT,
    "email" TEXT,
    "preferred_contact" TEXT DEFAULT 'phone',
    "created_at" TIMESTAMP(3) DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMP(3),
    "notes" TEXT,

    CONSTRAINT "customers_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "appointments" (
    "id" SERIAL NOT NULL,
    "customer_id" INTEGER NOT NULL,
    "appointment_type" TEXT,
    "vehicle_make" TEXT,
    "vehicle_model" TEXT,
    "vehicle_year" TEXT,
    "preferred_date" TEXT,
    "preferred_time" TEXT,
    "status" TEXT DEFAULT 'scheduled',
    "google_event_id" TEXT,
    "notes" TEXT,
    "created_at" TIMESTAMP(3) DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMP(3),

    CONSTRAINT "appointments_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "call_logs" (
    "id" SERIAL NOT NULL,
    "call_sid" TEXT,
    "caller_number" TEXT,
    "caller_name" TEXT,
    "duration_seconds" INTEGER,
    "transcript" TEXT,
    "summary" TEXT,
    "outcome" TEXT,
    "created_at" TIMESTAMP(3) DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "call_logs_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "company_info" (
    "id" SERIAL NOT NULL,
    "category" TEXT,
    "question" TEXT,
    "answer" TEXT,
    "is_active" BOOLEAN DEFAULT true,
    "created_at" TIMESTAMP(3) DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "company_info_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "users" (
    "id" SERIAL NOT NULL,
    "username" TEXT NOT NULL,
    "hashed_password" TEXT NOT NULL,
    "full_name" TEXT,
    "is_active" BOOLEAN NOT NULL DEFAULT true,
    "created_at" TIMESTAMP(3) DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "users_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "agent_settings" (
    "id" INTEGER NOT NULL DEFAULT 1,
    "agent_name" TEXT,
    "greeting" TEXT,
    "company_name" TEXT,
    "company_hours" TEXT,
    "company_address" TEXT,
    "company_phone" TEXT,
    "company_timezone" TEXT DEFAULT 'America/Chicago',
    "elevenlabs_voice_id" TEXT,
    "elevenlabs_voice_name" TEXT,
    "elevenlabs_model" TEXT DEFAULT 'eleven_flash_v2_5',
    "llm_model" TEXT DEFAULT 'gemini-2.5-flash',
    "agent_instructions" TEXT,
    "updated_at" TIMESTAMP(3),

    CONSTRAINT "agent_settings_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE UNIQUE INDEX "customers_phone_key" ON "customers"("phone");

-- CreateIndex
CREATE INDEX "appointments_customer_id_idx" ON "appointments"("customer_id");

-- CreateIndex
CREATE UNIQUE INDEX "call_logs_call_sid_key" ON "call_logs"("call_sid");

-- CreateIndex
CREATE UNIQUE INDEX "users_username_key" ON "users"("username");

-- AddForeignKey
ALTER TABLE "appointments" ADD CONSTRAINT "appointments_customer_id_fkey" FOREIGN KEY ("customer_id") REFERENCES "customers"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
