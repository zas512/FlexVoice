# Setup Guide

This guide walks you through setting up and running the project locally.

---

# Prerequisites

Ensure you have the following installed:

- Python 3.11+
- Git
- Docker & Docker Compose
- uv (Python package manager)
- ngrok
- Twilio Account
- Google Cloud Account
- Gemini API Key
- ElevenLabs API Key
- Deepgram API Key

---

# 1. Clone the Repository

```bash
git clone <repository-url>
cd autoace-voice-agent
```

---

# 2. Create a Virtual Environment

Create a virtual environment using **uv**.

```bash
uv venv
```

Activate the environment.

### Windows

```bash
.venv\Scripts\activate
```

### macOS / Linux

```bash
source .venv/bin/activate
```

---

# 3. Install Dependencies

Install all project dependencies from `pyproject.toml` and `uv.lock`.

```bash
uv sync
```

---

# 4. Configure Environment Variables

Copy the example environment file.

### Windows

```bash
copy .env.example .env
```

### macOS / Linux

```bash
cp .env.example .env
```

Open `.env` and update the required values.

You will need credentials for:

- Twilio
- Gemini
- ElevenLabs
- Deepgram

---

# 5. Start PostgreSQL

Start PostgreSQL using Docker.

```bash
docker-compose up -d
```

Verify the container is healthy.

```bash
docker-compose ps
```

---

# 6. Seed the Database

Populate the database with sample data.

```bash
uv run python seed_data.py
```

---

# 7. Configure Google Calendar

The application integrates with Google Calendar.

## Step 1

Go to the Google Cloud Console.

## Step 2

Create a new project or select an existing one.

## Step 3

Enable the **Google Calendar API**.

## Step 4

Create **OAuth 2.0 Credentials**.

Select:

```
Desktop Application
```

## Step 5

Download the credentials JSON file.

Rename it to:

```
credentials.json
```

Place it in the project root.

Example:

```text
autoace-voice-agent/
│
├── app/
├── credentials.json
├── .env
├── pyproject.toml
├── uv.lock
├── run.py
└── ...
```

---

# 8. Configure Twilio

## Purchase a Phone Number

Purchase a voice-enabled phone number from the Twilio Console.

---

## Install ngrok

Download ngrok:

https://ngrok.com/download

---

## Start ngrok

```bash
ngrok http 8000
```

Example output:

```
https://abc123.ngrok-free.app
```

Copy the generated URL.

---

## Update `.env`

Set:

```env
NGROK_URL=https://abc123.ngrok-free.app
```

---

## Configure Twilio Webhooks

Navigate to:

```
Twilio Console
→ Phone Numbers
→ Active Numbers
→ Select Your Number
```

Configure the following:

### Incoming Voice

Type:

```
Webhook
```

URL:

```
https://your-ngrok-url.ngrok-free.app/voice/incoming
```

Method:

```
POST
```

### Status Callback

URL:

```
https://your-ngrok-url.ngrok-free.app/webhook/status
```

Method:

```
POST
```

---

# 9. Run the Application

Run using the helper script.

```bash
uv run python run.py
```

Or start FastAPI directly.

```bash
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

---

# 10. Verify the Installation

## Health Check

```bash
curl http://localhost:8000/health
```

---

## Test Conversation Pipeline

```bash
curl http://localhost:8000/test/call
```

---

## API Documentation

Open:

```
http://localhost:8000/docs
```

---

## Test an Actual Phone Call

Call the Twilio phone number you configured.

If everything is configured correctly, the voice agent should answer and begin the conversation.

---

# Project Structure

```text
autoace-voice-agent/
│
├── app/
├── docker-compose.yml
├── pyproject.toml
├── uv.lock
├── run.py
├── seed_data.py
├── .env
├── .env.example
├── credentials.json
└── README.md
```

---

# Useful uv Commands

Install project dependencies:

```bash
uv sync
```

Add a runtime dependency:

```bash
uv add <package-name>
```

Add a development dependency:

```bash
uv add --dev <package-name>
```

Update the lock file:

```bash
uv lock
```

Run any Python script:

```bash
uv run python <script.py>
```

Run any command inside the project's virtual environment:

```bash
uv run <command>
```

---

# Troubleshooting

## PostgreSQL won't start

Check container status:

```bash
docker-compose ps
```

View logs:

```bash
docker-compose logs postgres
```

---

## Dependencies are missing

Reinstall all dependencies.

```bash
uv sync
```

---

## Twilio cannot reach the application

- Ensure ngrok is running.
- Verify `NGROK_URL` matches the current ngrok URL.
- Update the Twilio webhook URLs whenever the ngrok URL changes.

---

## Google Calendar authentication fails

Verify that:

- `credentials.json` exists in the project root.
- Google Calendar API is enabled.
- OAuth credentials were created as a **Desktop Application**.

---

# You're Ready!

Your voice agent is now configured and ready to receive calls through your Twilio phone number.