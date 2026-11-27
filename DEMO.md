# VoiceOps 3-minute demo

This walkthrough demonstrates the seeded maintenance dashboard, voice/text request flow, explicit technician confirmation, supervisor approval, and persisted audit history. It takes about 2 minutes 45 seconds. No API key or `.env` file is needed.

## Before recording

1. Start the app from the project root with `docker compose up --build` and open `http://localhost:5173`.
2. To begin with pristine seed data, run `docker compose exec backend python -m app.reset_demo` and type `RESET` after reviewing the warning. Reload the browser after resetting to create a fresh demo session. Do not include this preparation step in the recording.
3. Use a supported browser and grant microphone access if you plan to demonstrate speech. Alternatively, use the text transcript field; it exercises the same backend workflow and is the reliable fallback.

## Timed walkthrough

**0:00–0:25 — Overview.** Show the seeded T101 AC repair, T102 broken light, and high-priority T103 water leak. Point out that the dashboard uses mock facility data and requires no API credentials.

**0:25–0:50 — Technician view.** Open Technician, select Ravi, and show his in-progress AC repair, availability, and the voice interaction panel. Mention that speech input depends on browser support; text entry is available if recognition is unavailable.

**0:50–1:25 — Request an assignment.** Enter or say: “Assign the water leak on floor three to Imran.” Show the recognized/editable transcript and VoiceOps response, which checks current priority and availability and asks whether to request supervisor approval. Enter or say: “Yes, send it.”

**1:25–1:50 — Supervisor review.** Switch the header's **Simulated access** selector to **Supervisor**, open Approvals, and show the pending request, work-order details, recommendation reason, and requesting technician. Explain that this role switch is for demonstration only, not production authentication.

**1:50–2:25 — Approve and verify.** Approve the request. Show its final status and audit entry, then return to Work orders or Overview to show Imran assigned to T103 and his availability updated. Emphasize that the assignment changed only after explicit technician confirmation and supervisor approval.

**2:25–2:45 — Close.** Summarize that VoiceOps uses deterministic intent matching and seeded SQLite records. It does not connect to a real CMMS, authenticate real users, or provide repair instructions; speech recognition and synthesis vary by browser and device.
