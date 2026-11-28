# Free demo deployment: Cloudflare Pages + Render

This guide deploys the existing React/Vite frontend to Cloudflare Pages Free and
the FastAPI backend to a Render Free web service. It uses no paid database or
API key. Keep both platform services on their **Free** options; do not attach a
payment method or choose a paid plan if the requirement is a strict zero-rupee budget.

## Important data and security limits

Render Free has no persistent disk. The SQLite file is disposable and can be
lost when the service sleeps, restarts, or redeploys. When the file is absent,
VoiceOps initializes the schema and restores its sample work orders and
technicians. Pending approvals, decisions, demo sessions, and audit history in
the lost file do not come back. This deployment is for mock demo data only.

The role selector intentionally lets any public visitor choose the simulated
Supervisor identity. CORS only controls which browser origins may read API
responses; it does not authenticate people or protect the demo workflow.
Never enter real operational or personal data.

Render Free services sleep after 15 minutes without inbound traffic and usually
take about a minute to wake. For a live demo, open the API health URL shortly
before presenting, wait for `{"status":"ok"}`, then refresh the Pages site.
The first browser request can be slow or time out; retry once the health check
responds.

## Deployment order

Deploy the backend first so you have its HTTPS URL. Then deploy Pages with that
URL as `VITE_API_BASE_URL`. Finally, set the Pages production origin as
`FRONTEND_ORIGIN` on Render and redeploy the backend. The frontend origin is
available after Pages creates the project URL, for example
`https://voiceops-demo.pages.dev`.

If either service URL changes, update the corresponding environment variable
and redeploy the service that consumes it:

- Render URL changes: update `VITE_API_BASE_URL` in Pages and rebuild Pages.
- Pages URL changes: update `FRONTEND_ORIGIN` in Render and redeploy the API.

## 1. Create the Render backend

1. Sign in to Render and choose **New > Web Service**. Connect the GitHub
   repository `Jahsid/VoiceOps` and authorize repository access if prompted.
2. Select the deployment branch (`master` for the current repository state).
   Configure:

   | Setting | Value |
   | --- | --- |
   | Root directory | `backend` |
   | Runtime | `Python 3` |
   | Build command | `pip install -r requirements.txt` |
   | Start command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
   | Instance type | `Free` |
   | Health check path | `/health` |

3. Add this environment variable before the first deploy:

   | Key | Value |
   | --- | --- |
   | `DB_PATH` | `/tmp/voiceops.db` |

4. Leave `FRONTEND_ORIGIN` unset for this initial deployment. Create the web
   service and wait for its deploy to finish. Record the assigned HTTPS URL,
   such as `https://voiceops-api.onrender.com`.

The selected Python runtime uses the start command above and reads Render's
`PORT`. The backend Dockerfile also uses `PORT` with an `8000` fallback for
Docker-based local runs; Compose remains configured for container port 8000.

## 2. Create the Cloudflare Pages frontend

1. In Cloudflare, open **Workers & Pages > Create application > Pages > Connect
   to Git** and select `Jahsid/VoiceOps`.
2. Select the same production branch as Render. Configure:

   | Setting | Value |
   | --- | --- |
   | Root directory | `frontend` |
   | Build command | `npm run build` |
   | Build output directory | `dist` |

3. Add this Pages build environment variable:

   | Key | Value |
   | --- | --- |
   | `VITE_API_BASE_URL` | `https://<your-render-service>.onrender.com` |

   Use the exact Render HTTPS origin, with no `/api` suffix. This value is
   included in public frontend code, so it must contain no secrets.

4. Save and deploy. Record the Pages production origin, such as
   `https://voiceops-demo.pages.dev`.

## 3. Allow the Pages origin in the backend

1. Open the Render service's **Environment** settings.
2. Set `FRONTEND_ORIGIN` to the exact Pages production origin, including
   `https://` and with no trailing slash, for example
   `https://voiceops-demo.pages.dev`.
3. Save changes and redeploy the backend. FastAPI allows only this configured
   origin, the API methods used by the app (`GET`, `POST`, `OPTIONS`), and the
   `Authorization` and `Content-Type` headers. It does not enable credentialed
   cookies or wildcard origins.

## 4. Verify the public demo

1. Open `https://<your-render-service>.onrender.com/health`; wait for
   `{"status":"ok"}`. A sleeping service may take about a minute.
2. Open the Cloudflare Pages HTTPS URL and confirm work orders and technicians
   load. The browser console should show no CORS errors.
3. Try typed interaction and, in a supported browser, microphone interaction.
   Speech recognition availability and speech processing are browser-dependent;
   no VoiceOps API key is needed.
4. Select a technician, make an assignment request, confirm it, switch to the
   simulated Supervisor, approve or reject, and inspect audit history.
5. Expect all database-backed state to disappear after a Render sleep/restart
   or redeploy. The next request initializes a fresh database and seed data.

## Reset demo data on Render

The interactive `python -m app.reset_demo` command remains available for local
Docker Compose, but Render Free does not provide shell access or one-off jobs.
To reset the hosted demo, trigger a manual deploy of the current backend branch
from Render's **Manual Deploy** menu. Render's ephemeral filesystem means this
creates a fresh database on startup. This reset deletes the current demo
sessions, confirmations, approvals, decisions, and audit events. Do not use
this procedure if you need to preserve demo history.

Locally, Compose retains the named `voiceops-data` volume. Its documented
interactive reset remains:

```powershell
docker compose exec backend python -m app.reset_demo
```

## Free-tier limits to plan around

- Render Free web services use 512 MB RAM and 0.1 CPU, sleep after 15 idle
  minutes, and can take around a minute to wake. They can also restart at any
  time.
- Render grants 750 free instance-hours per workspace per calendar month.
  Spun-down time does not count; if the workspace exhausts this allowance,
  free web services are suspended until the next month.
- Render Free has no persistent disk or shell/SSH access, so the SQLite file
  and all workflow history are not durable. Do not use this for production or
  real work orders.
- Render also applies workspace outbound bandwidth and build-pipeline limits.
  Stay within the displayed free allowances; do not select a paid plan or add
  billing details for this strict zero-rupee deployment.
- Cloudflare Pages Free currently allows up to 500 builds per month, one
  concurrent build, 20,000 files per site, and 25 MiB per asset.
- Browser microphone speech recognition varies by browser and may rely on the
  browser vendor's speech service. Text entry remains available as a fallback.

## Local Docker Compose compatibility

No hosted URLs or secrets are required for local Compose. Without
`VITE_API_BASE_URL`, the frontend requests remain same-origin `/api/...` paths
and Vite proxies them to `http://backend:8000`. Compose continues to set
`DB_PATH=/app/data/voiceops.db` and mount the persistent `voiceops-data`
volume. The backend binds to port 8000 when `PORT` is not set.
