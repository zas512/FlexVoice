FlexVoice setup and demo guide
==============================

1. Get the project
------------------
Install Git and Docker with the Compose plugin. On Windows or macOS, start
Docker Desktop. Docker runs Python, Node.js, PostgreSQL, and Redis for you.
Check that "docker info" shows a Server section and "docker compose version"
prints a version.

    git clone https://github.com/zas512/FlexVoice.git
    cd FlexVoice

If you already have a checkout, open a terminal in the folder containing
docker-compose.yml. Run the commands below from that folder.

2. Configure the first startup
------------------------------
Copy the example settings once. Use the command for your shell.

    PowerShell:  if (!(Test-Path .env)) { Copy-Item .env.example .env }
    macOS/Linux: test -f .env || cp .env.example .env

Open .env in a text editor. Keep credentials in this local file.

    JWT_SECRET          Generate a long random secret with a password manager.
    ADMIN_USERNAME      Choose the dashboard username.
    ADMIN_PASSWORD      Choose a password before the first startup.
    COMPANY_NAME        Business name the receptionist should use.
    COMPANY_HOURS       Example: Monday through Friday 9 AM to 6 PM
    COMPANY_TIMEZONE    Example: Asia/Karachi or America/Chicago
    COMPANY_ADDRESS     Address to give callers.
    COMPANY_PHONE       Public business contact number.
    AGENT_NAME          Name used in the default greeting.

For conversations, set GEMINI_API_KEY to your Google Gemini API key and
LLM_MODEL to a model enabled for that key. The automated tests below use
simulated model responses and can run without provider credentials.

Keep the example URLs for a local demo. Compose supplies the internal
database and Redis addresses. ElevenLabs is optional for a custom voice.
Twilio can speak the responses and collect speech input itself. Leave
GOOGLE_SERVICE_ACCOUNT_FILE empty to store appointments in PostgreSQL only.

3. Start the app
----------------
    docker compose up -d --build flexvoice-app web
    docker compose ps

Compose starts PostgreSQL and Redis as dependencies. The API applies the
database migrations and seeds the admin account and sample business FAQs.
The first build can take several minutes.

Open http://localhost:8000/health and check that services.postgres and
services.redis are both true. Open http://localhost:3000 and sign in using
the admin credentials from step 2. If startup fails, inspect the logs:

    docker compose logs --tail 100 flexvoice-app web postgres redis

In Settings, configure bookable service names and durations, the business timezone,
and opening intervals for each weekday. For split shifts, enter intervals such as
09:00-12:00,13:00-17:00. An empty day is closed. Existing weekday-range settings
are converted when possible. Review the weekly editor before accepting calls.
The initial catalog offers Consultation and Service, both 60 minutes.

For remote dashboard access, set PUBLIC_API_URL to the public HTTPS API origin and
WEB_ORIGIN to the dashboard origin in .env. Rebuild the web container after changing
PUBLIC_API_URL. For a production deployment set ENVIRONMENT=production and configure
TWILIO_AUTH_TOKEN. Unsigned simulation is available only in development when
ALLOW_UNSIGNED_LOCAL_CALLS=true.

4. Test locally
---------------
Run the booking tests inside the API container:

    docker compose exec flexvoice-app uv run python -m unittest discover -s tests -v

Look for OK. These tests cover confirmation, corrections, business questions,
conflicting bookings, and a signed Twilio webhook.

With Gemini configured, exercise the running server using the call simulator:

    docker compose exec flexvoice-app uv run python scripts/simulate_call.py

It sends an incoming call and one booking request. Inspect both XML responses
for a Gather containing Say or Play. The simulator stops before confirmation.

5. Connect a real phone
-----------------------
Use a voice-enabled Twilio number. Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN,
and TWILIO_PHONE_NUMBER in .env using that number's account. Include the
country code in the phone number.

Install ngrok and connect it to your ngrok account. In a second terminal run:

    ngrok http 8000

Keep the tunnel running. Copy its HTTPS forwarding address into
PUBLIC_BASE_URL in .env, for example https://your-domain.ngrok.app.
Apply the updated settings from the project terminal:

    docker compose up -d flexvoice-app

In Twilio Console, select Phone Numbers > Manage > Active numbers, then
select your number. Under Voice Configuration, save these two POST webhooks,
replacing the example domain with your tunnel's hostname:

    A call comes in       https://your-domain.ngrok.app/voice/incoming
    Call status changes   https://your-domain.ngrok.app/webhook/status

If the tunnel address changes, update PUBLIC_BASE_URL and both Twilio URLs,
then reapply the settings with the same Compose command.

6. Demonstrate a complete booking
---------------------------------
Call your Twilio number. Ask for a consultation and give your name. Ask
"When are you open?" midway through booking. Choose a future weekday and
a time within business hours. When the agent reads back the details, change
the time once, then say "Yes, please" after the revised readback.

Listen for the appointment reference. Refresh Appointments in the dashboard
and check the name, date, and revised time. The service duration determines how much time it occupies on the shared schedule.

For an existing appointment change, the agent records a callback request. Staff
review the number and reason under Calls > Requested callbacks, contact the caller,
and mark it handled. A caller using the original calling number can also ask for
their recent active bookings if they missed the reference.

With Google Calendar connected, staff can cancel a booking from Appointments.
If a calendar operation fails, the row offers Retry calendar sync. Retry after
restoring calendar access. The booking reference is issued from the database.

If the call fails, watch the API logs while dialing:

    docker compose logs -f flexvoice-app

No incoming POST usually points to the tunnel or Twilio URL. For HTTP 403,
check the Twilio account auth token and the exact public webhook URL. If the
greeting works but every spoken turn asks you to repeat, check the Gemini
key and model. Press Ctrl+C to leave the log viewer.

7. Stop the demo
----------------
Press Ctrl+C in the ngrok terminal, then run:

    docker compose down

The named database volume retains your bookings. To resume the local app:

    docker compose up -d flexvoice-app web

Development checks
------------------
From the project root on Windows, create the project's Python 3.14 environment
if needed, activate it, and install the locked dependencies:

    uv venv --allow-existing --python 3.14 .venv
    .\.venv\Scripts\Activate.ps1
    uv sync --active --frozen
    prisma generate
    ruff check .
    ruff format --check .
    pyright
    python -m unittest discover -s tests

On macOS/Linux, activate with `source .venv/bin/activate`. For the dashboard,
run `npm ci`, `npm run lint` and `npm run build` from the web directory.
