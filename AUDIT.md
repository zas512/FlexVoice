# FlexVoice production workflow audit

The review covered the single-business inbound Twilio workflow at commit 507dbb5.
The table records the findings and the behavior implemented in response.

| Original finding | Revised workflow |
| --- | --- |
| Free-text service types and one fixed duration | Staff configure a service catalog. Each reservation stores its duration and the business timezone used for booking. Older records retain their 60-minute duration. |
| Unsupported opening-hours text allowed bookings at any time | The weekly editor supports closed days and multiple intervals per day. Legacy weekday ranges convert to weekly hours. Unrecognized legacy hours close booking until staff configure them. |
| The caller had to guess a time and confirm before checking it | The agent checks the shared schedule and the connected calendar, offers up to three times on the requested day, and rechecks the slot during reservation. |
| Draft lost on confirmation failure or repeated callbacks | A reviewed draft carries a stable request ID. Redis compares draft revisions. PostgreSQL serializes reservations and stores a unique request ID and retrievable receipt. |
| The caller could lose the reference after disconnecting | Active reservations can be looked up using the original calling number. Older reservations use the stored customer number. |
| Existing appointment changes had no handoff | The agent records a callback request in the database. Staff can review and close it in Calls. Existing reservations remain in place during follow-up. |
| Calendar writes could fail silently and cancellations could leave events busy | Each connected booking has a durable sync state. Creation and cancellation use repeatable calendar operations. Staff can retry pending work in Appointments. |
| Startup overwrote dashboard customization | Seeding creates settings for a new installation and preserves existing settings. |
| Contact edits trusted a supplied phone number | Saving a contact requires a match with the incoming calling number. Production requires signed Twilio webhooks. |
| Missing Twilio credentials disabled verification | Startup requires an auth token outside explicitly enabled development simulation. The webhook handler also checks this configuration. |
| Incoming calls, speech turns, and cleanup shared one hourly quota | The call-start quota applies at entry. Signed callbacks continue independently. Active-call entries expire if the terminal callback is lost. |
| Dashboard could show the wrong date and omit customer details | Date-only values display as calendar dates. The query includes the customer and preserves the name supplied for each new booking. |
| Remote dashboard builds used localhost | Compose passes the public API origin at build time. Configure PUBLIC_API_URL and WEB_ORIGIN for the deployment. |
| Health checks reported success when storage failed | Readiness returns HTTP 503 for unavailable PostgreSQL or Redis, updates the health metric, and is routed by the reverse proxy. |
| Windows bootstrap ignored a successful database probe | The script checks the probe exit code. |
| Analytics returned invented measurements | Unmeasured performance fields return null. |

## Operating scope

The scheduler has one shared resource per installation. Businesses that book
multiple staff or rooms simultaneously need resource-specific availability.
Voice requests to change existing reservations go to staff for follow-up.
The callback queue and pending calendar syncs require staff attention.

Before going live with a particular business, verify its service durations,
timezone, hours, FAQ records, and callback staffing. Place a real inbound call
through its public deployment, retrieve the reference, and verify a calendar
creation and cancellation with its Google account. See [setup.md](setup.md).

## Verification

The local PostgreSQL 16 check applied all four migrations and exercised two
concurrent confirmations, conflict rejection, caller-scoped retrieval, customer
display, cancellation, seed persistence, and staff callback completion. A
simulated Google Calendar write failure left a pending record that staff could
retry successfully. The dashboard production build and 13 backend regression
tests passed. Real Twilio audio, Gemini interpretation, and Google Calendar
credentials still need a deployment-specific acceptance call.
