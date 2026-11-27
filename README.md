# VoiceOps

VoiceOps is a voice-first maintenance assistant prototype for frontline workers in India. It includes a React operations dashboard, technician workspace, deterministic priority recommendations, browser voice interaction, and a supervisor approval workflow backed by FastAPI and SQLite mock data. Work-order assignments change only after a supervisor approves a technician's confirmed request.

## Requirements

- Docker Desktop with Docker Compose, or:
  - Node.js 20+
  - Python 3.11+

No API keys or `.env` file are required. The backend makes no external service calls; browser speech recognition may use the browser vendor's configured speech service.

## Start with Docker Compose

From the project root, run:

```powershell
docker compose up --build
```

Open [http://localhost:5173](http://localhost:5173) for the dashboard. The frontend port is configurable with `FRONTEND_PORT` (default `5173`); the backend port is configurable with `BACKEND_PORT` (default `8000`).

The backend health check is available at [http://localhost:8000/health](http://localhost:8000/health), and its interactive API documentation is at [http://localhost:8000/docs](http://localhost:8000/docs). Compose waits for this health check before starting the frontend, so the first dashboard request is not sent to an unready API.

SQLite data is stored in the `voiceops-data` Docker volume and is seeded on first startup. Stop the services with `Ctrl+C`; run `docker compose down` to remove the containers while keeping the database volume.

Use the sidebar to switch between Overview, Work orders, Technician, and Approvals. Work-order rows open a detail view. The header's **Simulated access** selector switches between Ravi, Asha, Imran, and Supervisor for the demo. This is a demonstration role switcher, **not production authentication**; it does not prove a user's identity or provide real-world access control.

The Overview ranks work orders High, Medium, then Low and lists eligible available technicians. It avoids suggesting technicians with active assignments and lists tied candidates instead of selecting arbitrarily. In-progress work is not automatically interrupted. Safety-related incidents require human review; VoiceOps does not provide repair instructions.

The deterministic interpreter supports:

- “What am I working on?”
- “Who is available?”
- “There is a water leak on floor three. What should I do?”
- “Assign the water leak on floor three to Imran.”
- “Yes, send it.” / “No, cancel.”
- “What is the status of my request?”

For an assignment, VoiceOps checks the matching work order, configured priority, and live technician availability, then asks for a separate, explicit confirmation before creating a pending supervisor request. Ambiguous tasks and unavailable technicians are not submitted. A confirmation is tied to the exact work order and proposed technician for that demo session and expires after five minutes. Cancellation before confirmation creates no approval request. A supervisor approval revalidates the work order and availability, then updates the assignment transactionally and records an audit event. Rejections leave the assignment unchanged and may include a supervisor note.

The backend exposes read-only recommendations at `GET /api/recommendations`; technician requests at `POST /api/approvals` (only for the exact proposal awaiting that session's explicit confirmation); supervisor-only listing and decisions at `GET /api/approvals`, `POST /api/approvals/{id}/approve`, and `POST /api/approvals/{id}/reject`; and supervisor-only audit history at `GET /api/audit`. The frontend receives a server-issued demo session token and sends it as a bearer token. Because anyone with access to this prototype can switch into the demo Supervisor role, these checks are for workflow demonstration only—not production authentication or security.

Speech recognition is provided by the browser's Web Speech API and is not available in every browser. Recent Chrome and Edge releases are the best-supported demo targets; Safari support varies by version and device, and Firefox does not consistently provide speech recognition. Check the target browser/device before recording. Use a compatible browser with microphone permission enabled; outside `localhost`, browsers generally require a secure (HTTPS) origin. If recognition is unsupported or permission is denied, use the on-screen text input. The UI shows microphone, recognition, playback, and API errors rather than requiring voice to use the workflow. English intent interpretation is supported; Hindi and Kannada recognition can be selected where the browser offers them, but understanding those transcripts is best-effort and not guaranteed. Speech synthesis voices and pronunciation also vary by browser and device. Depending on browser configuration, speech recognition may use a vendor-operated service; do not use sensitive real operational data in this mock demo.

## Run locally without Docker

Start the backend in one terminal:

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

In another terminal, start the frontend:

```powershell
cd frontend
npm install
npm run dev
```

The local Vite server proxies `/api` requests to `http://127.0.0.1:8000`. The backend creates its SQLite database at `backend/voiceops.db` by default; set `DB_PATH` to use another location.

## Testing

Run backend unit, interpreter, authorization, recommendation, and approval workflow tests from the `backend` directory:

```powershell
python -m unittest discover -s tests -v
```

Build and audit the frontend from the `frontend` directory:

```powershell
npm run build
npm audit
```

Build and start the complete app from the project root:

```powershell
docker compose up --build
```

To rebuild the containers while keeping the existing demo database:

```powershell
docker compose down
docker compose up --build
```

The database and seed rows are initialized automatically on a new volume. Ordinary startup does not reset existing records. Approval history persists across container restarts as long as the `voiceops-data` volume is retained.

### Resetting demo data

Reset is an explicit, destructive action; it is never run during application startup. With the Compose stack running, execute:

```powershell
docker compose exec backend python -m app.reset_demo
```

Read the database path and data-loss warning, then type exactly `RESET` when prompted. Any other input cancels without changing data. A confirmed reset restores T101–T103 and Ravi, Asha, and Imran to the original seed values, and clears approval requests, audit events, demo sessions, and pending voice confirmations. Reload the browser after resetting because its previous demo session has been revoked. Back up or discard any demo data you want to keep before confirming.

Manually check the existing API endpoints (`GET /health`, `GET /api/work-orders`, `GET /api/technicians`, and `GET /api/work-orders/{work_order_id}`) and `GET /api/recommendations`. Voice requests use `POST /api/interpret` with JSON containing `text` and `technician`; the Stage 3 read-only commands remain available without a demo session. For example:

```powershell
Invoke-RestMethod -Method Post http://localhost:8000/api/interpret -ContentType "application/json" -Body '{"text":"Who is available?","technician":"Ravi"}'
```

To manually test voice in a real browser, open the Technician view, select a technician, press **Speak to VoiceOps**, grant microphone access, say a supported request, correct the transcript if needed, and submit it. Check the spoken response and mute control. Automated builds and API tests do not verify microphone capture or device speech playback; test those manually on the target browser and device.

For a timed, reproducible walkthrough, see [DEMO.md](./DEMO.md).

### Supervisor approval demonstration

1. In the Technician view, select Ravi and say or type: **“Assign the water leak on floor three to Imran.”**
2. Verify that VoiceOps names the live priority and availability and asks whether to request supervisor approval. Say or type **“Yes, send it.”** to submit, or **“No, cancel.”** to discard it.
3. Use the header's **Simulated access** selector to switch to **Supervisor**, then open **Approvals**.
4. Review the work-order details, proposed and requesting technicians, recommendation reason, and timestamp. Approve with an optional note or reject with an optional note.
5. Confirm the final status and audit entry. On approval, return to Overview or Work orders to see the updated assignee and availability; rejection preserves the existing assignment.
6. To try the approval-status voice intent, switch back to the requesting technician and ask **“What is the status of my request?”**

The role selector creates server-side demo sessions and is intentionally available to any demo user. This models role-specific UI/API behavior only; it is not an authentication system. Sessions last up to eight hours, while the pending voice confirmation lasts five minutes. Restarting the backend preserves approvals and audit history in SQLite, but a lost or expired demo session cannot confirm its pending proposal.

## Included mock data

| Work order | Issue | Location | Priority | Technician | Status |
| --- | --- | --- | --- | --- | --- |
| T101 | AC repair | Floor 2 | Medium | Ravi | In Progress |
| T102 | Broken light | Floor 1 | Low | Asha | Pending |
| T103 | Water leak | Floor 3 | High | Unassigned | Unassigned |

Technicians: Ravi (Busy), Asha (Busy), and Imran (Available).

## Configuration

`.env.example` documents the optional local configuration. Docker Compose works without copying it or providing any secrets. Set `FRONTEND_PORT` or `BACKEND_PORT` to change the host ports, or `DB_PATH` when running the backend directly.

## Project structure

```text
backend/
  app/
    database.py
    interpreter.py
    main.py
    reset_demo.py
  tests/
    test_approval_workflow.py
    test_interpreter.py
    test_work_order_lookup.py
  Dockerfile
  requirements.txt
frontend/
  src/
    App.jsx
    main.jsx
    styles.css
    VoiceAssistant.jsx
  Dockerfile
  index.html
  package.json
  vite.config.js
docker-compose.yml
DEMO.md
```
