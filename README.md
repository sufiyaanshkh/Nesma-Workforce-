# NESMA Workforce

Self-hostable workforce + event/project tracker for NESMA Event Productions.

## Included
- GPS/geofence clock-in/out
- Break tracking
- Employee management
- Projects/events
- Project/task time tracking
- Timesheets
- Leave requests
- Dashboard + system health
- JSON API suitable for WhatsApp integration
- SQLite zero-cost default; PostgreSQL-ready via DATABASE_URL

## Run locally
Python:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Open http://localhost:8000

Docker:
```bash
docker compose up --build -d
```

## GPS
The employee must open the dashboard on a phone and allow location access. Default Hubli office geofence is seeded at 15.3647, 75.1240 with 150m radius. Change this in the `locations` table or extend the admin API before production.

## Production notes
- Put the app behind HTTPS because browser GPS requires a secure context (localhost is exempt).
- Set DATABASE_URL to PostgreSQL for persistent multi-instance deployment.
- Add authentication/RBAC before exposing the admin dashboard publicly.
- WhatsApp Cloud API requires Meta credentials and its current business messaging rules/fees; this release exposes a clean backend to add that webhook without pretending it is connected.
- CP-E45Q is not assumed to provide RTSP/ONVIF; use it separately through the CP PLUS ecosystem unless your firmware/model exposes a supported stream.

## WhatsApp Cloud API integration

The project now includes `app/whatsapp.py` and these FastAPI routes:

- `GET /api/whatsapp/webhook` — Meta webhook verification
- `POST /api/whatsapp/webhook` — inbound messages, interactive replies, and location messages
- `GET /api/whatsapp/status` — integration configuration status

Supported commands in the current integration:

- `hi`, `hello`, `menu`, `help`
- `clock in` — asks for WhatsApp location and applies the Hubli geofence
- `clock out` — asks for location and closes the active attendance session
- `break` — starts/ends the active break
- `today`, `attendance` — attendance summary
- `hours`, `timesheet` — project-hours summary
- `projects` — active projects
- owner-only `status`, `health`, `system`, `office`

### Configure Meta

Copy `.env.example` to `.env` and set:

```env
META_GRAPH_VERSION=v23.0
META_WHATSAPP_TOKEN=YOUR_META_ACCESS_TOKEN
META_WHATSAPP_PHONE_NUMBER_ID=YOUR_PHONE_NUMBER_ID
META_WHATSAPP_VERIFY_TOKEN=YOUR_RANDOM_WEBHOOK_SECRET
NESMA_OWNER_PHONE=9198XXXXXXXX
```

Point the Meta webhook to:

```text
https://YOUR_PUBLIC_DOMAIN/api/whatsapp/webhook
```

Use the same value as `META_WHATSAPP_VERIFY_TOKEN` in the Meta webhook verification settings.

Until `META_WHATSAPP_TOKEN` and `META_WHATSAPP_PHONE_NUMBER_ID` are set, outbound messages run in safe **mock mode** and are returned as payloads rather than being sent to Meta.

### Important production note

The app does not pretend that WhatsApp is connected without Meta credentials. The code and webhook integration are included, but the actual WhatsApp number, business account, access token, and public HTTPS webhook must be configured by the account owner.
