# FlexVoice — Customizable VoIP / Realtime Voice Agent

FlexVoice is a generalized, customizable VoIP and real-time voice agent framework. It enables organizations to host AI voice assistants that handle inbound and outbound calls, capture customer information, book appointments, check statuses, and route inquiries dynamically.

## Features

- **Multi-Tenant Routing**: Dynamically maps phone numbers and configurations to distinct business identities.
- **Customizable Prompting**: Define and update agent instructions, company details, names, hours, and addresses dynamically.
- **Structured Database Integration**: Backed by PostgreSQL with models for customers, call logs, appointments, and company knowledge base records.
- **Real-Time Voice Streaming**: Integrates with LiveKit and Twilio for low-latency WebRTC/SIP call streaming.
- **Structured Logging & Metrics**: Pre-configured with Prometheus metrics (prefixed `flexvoice_`) and structured JSON logging.
- **Google Calendar Sync**: Integrates with Google Calendar API to manage appointments.
