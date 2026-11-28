from contextlib import asynccontextmanager
import os

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.database import (
    cancel_voice_confirmation,
    create_demo_session,
    create_recommendations,
    decide_approval,
    get_actor_approval_status,
    get_demo_session,
    get_work_order as find_work_order,
    initialize_database,
    is_technician_eligible,
    list_approval_requests,
    list_audit_events,
    list_technicians,
    list_work_orders,
    set_voice_confirmation,
    submit_voice_confirmation,
)
from app.interpreter import (
    format_location,
    interpret_request,
    is_safety_related,
    parse_workflow_intent,
)


class InterpretationRequest(BaseModel):
    text: str
    technician: str


class DemoSessionRequest(BaseModel):
    role: str
    actor: str


class ApprovalCreateRequest(BaseModel):
    work_order_id: str
    proposed_technician: str


class ApprovalDecisionRequest(BaseModel):
    reason: str = ""


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(title="VoiceOps API", version="0.1.0", lifespan=lifespan)

frontend_origin = os.environ.get("FRONTEND_ORIGIN", "").strip().rstrip("/")
if frontend_origin:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[frontend_origin],
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )


def _session_from_header(authorization: str | None) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Choose a demo role before continuing.")
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="The demo session is invalid or expired.")
    session = get_demo_session(token)
    if session is None:
        raise HTTPException(status_code=401, detail="The demo session is invalid or expired.")
    return session


def _require_role(session: dict, role: str) -> None:
    if session["role"] != role:
        raise HTTPException(
            status_code=403,
            detail=f"This demo action requires the {role} role.",
        )


def _require_technician(session: dict, requested_technician: str) -> None:
    _require_role(session, "technician")
    if session["actor"].casefold() != requested_technician.casefold():
        raise HTTPException(
            status_code=403,
            detail="The selected technician does not match this demo session.",
        )


def _approval_error(error: str) -> HTTPException:
    messages = {
        "work_order_not_found": (404, "Work order not found."),
        "technician_not_found": (404, "Proposed technician not found."),
        "already_assigned": (409, "That technician is already assigned to this work order."),
        "work_order_not_open": (409, "This work order is no longer open."),
        "work_order_changed": (
            409,
            "The work order changed after this request was started. Refresh and request again.",
        ),
        "technician_unavailable": (409, "The proposed technician is not currently available."),
        "technician_has_active_assignment": (
            409,
            "The proposed technician already has an active assignment.",
        ),
        "proposal_no_longer_valid": (409, "The proposed assignment is no longer valid."),
        "no_confirmation": (409, "An explicit confirmation is required before creating an approval request."),
        "confirmation_expired": (409, "The assignment confirmation expired. Start the request again."),
        "proposal_mismatch": (409, "This request does not match the proposal awaiting confirmation."),
    }
    status_code, message = messages.get(error, (409, "The approval request could not be completed."))
    return HTTPException(status_code=status_code, detail=message)


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/work-orders")
def get_work_orders() -> list[dict]:
    return list_work_orders()


@app.get("/api/work-orders/{work_order_id}")
def get_work_order(work_order_id: str) -> dict:
    work_order = find_work_order(work_order_id)
    if work_order is None:
        raise HTTPException(status_code=404, detail="Work order not found")
    return work_order


@app.get("/api/technicians")
def get_technicians() -> list[dict]:
    return list_technicians()


@app.post("/api/demo/sessions")
def open_demo_session(request: DemoSessionRequest) -> dict:
    role = request.role.strip().casefold()
    actor = request.actor.strip()
    if role == "technician":
        technician = next(
            (person for person in list_technicians() if person["name"].casefold() == actor.casefold()),
            None,
        )
        if technician is None:
            raise HTTPException(status_code=422, detail="Choose an existing demo technician.")
        actor = technician["name"]
    elif role == "supervisor":
        if actor.casefold() not in {"supervisor", "shift supervisor"}:
            raise HTTPException(status_code=422, detail="Choose the simulated supervisor identity.")
        actor = "Supervisor"
    else:
        raise HTTPException(status_code=422, detail="Role must be technician or supervisor.")
    token, session = create_demo_session(role, actor)
    return {
        "access_token": token,
        "role": session["role"],
        "actor": session["actor"],
        "expires_at": session["expires_at"],
        "simulated": True,
    }


@app.get("/api/demo/sessions/current")
def get_current_demo_session(
    authorization: str | None = Header(default=None),
) -> dict:
    session = _session_from_header(authorization)
    return {
        "role": session["role"],
        "actor": session["actor"],
        "expires_at": session["expires_at"],
        "simulated": True,
    }


@app.get("/api/recommendations")
def get_recommendations() -> list[dict]:
    return create_recommendations()


@app.post("/api/approvals")
def request_approval(
    request: ApprovalCreateRequest,
    authorization: str | None = Header(default=None),
) -> dict:
    session = _session_from_header(authorization)
    _require_role(session, "technician")
    approval, result = submit_voice_confirmation(
        session["token_hash"],
        request.work_order_id,
        request.proposed_technician,
    )
    if result == "duplicate":
        raise HTTPException(
            status_code=409,
            detail={"message": "An identical approval request is already pending.", "request": approval},
        )
    if approval is None:
        raise _approval_error(result)
    return approval


@app.get("/api/approvals")
def get_approval_requests(
    authorization: str | None = Header(default=None),
) -> list[dict]:
    session = _session_from_header(authorization)
    _require_role(session, "supervisor")
    return list_approval_requests()


@app.post("/api/approvals/{request_id}/approve")
def approve_request(
    request_id: str,
    request: ApprovalDecisionRequest,
    authorization: str | None = Header(default=None),
) -> dict:
    session = _session_from_header(authorization)
    _require_role(session, "supervisor")
    approval, result = decide_approval(request_id, "Approved", session["actor"], request.reason)
    if approval is None:
        raise _approval_error(result)
    if result == "already_decided":
        raise HTTPException(status_code=409, detail=f"This request is already {approval['status'].lower()}.")
    return approval


@app.post("/api/approvals/{request_id}/reject")
def reject_request(
    request_id: str,
    request: ApprovalDecisionRequest,
    authorization: str | None = Header(default=None),
) -> dict:
    session = _session_from_header(authorization)
    _require_role(session, "supervisor")
    approval, result = decide_approval(request_id, "Rejected", session["actor"], request.reason)
    if approval is None:
        raise _approval_error(result)
    if result == "already_decided":
        raise HTTPException(status_code=409, detail=f"This request is already {approval['status'].lower()}.")
    return approval


@app.get("/api/audit")
def get_audit_history(
    authorization: str | None = Header(default=None),
) -> list[dict]:
    session = _session_from_header(authorization)
    _require_role(session, "supervisor")
    return list_audit_events()


def _handle_workflow_intent(
    intent: dict,
    request: InterpretationRequest,
    session: dict | None,
    authorization: str | None,
) -> dict:
    name = intent["intent"]
    if session is None:
        session = _session_from_header(authorization)
    if name == "assignment_request":
        _require_technician(session, request.technician)
        if intent.get("response"):
            return intent
        order = find_work_order(intent["work_order_id"])
        if order is None:
            return {
                "intent": name,
                "response": "That work order is no longer available. Please check the issue and floor, then try again.",
            }
        if order["status"].casefold() in {"completed", "closed", "cancelled"}:
            return {"intent": name, "response": "That work order is closed and cannot be reassigned."}
        proposed = intent["proposed_technician"]
        if order["technician"] and order["technician"].casefold() == proposed.casefold():
            return {"intent": name, "response": f"{proposed} is already assigned to this work order."}
        recommendation = next(
            (item for item in create_recommendations() if item["work_order_id"] == order["id"]),
            None,
        )
        eligible, eligibility = is_technician_eligible(proposed, order["id"])
        if not eligible:
            response_text = (
                f"I can't prepare that request because {eligibility.lower()} "
                "No approval request was created."
            )
            if recommendation and recommendation["requires_supervisor_escalation"]:
                response_text += " No available eligible technician was found; please escalate to a supervisor."
            elif recommendation and recommendation["eligible_technicians"]:
                options = ", ".join(recommendation["eligible_technicians"])
                response_text += f" Other eligible technicians are {options}; please choose one explicitly."
            return {
                "intent": name,
                "response": response_text,
            }
        eligible_options = recommendation["eligible_technicians"] if recommendation else []
        reason = (
            f"{order['priority']} priority {order['issue']} at {order['location']}; "
            f"{proposed} is available and was explicitly requested by {session['actor']}."
        )
        if len(eligible_options) > 1:
            reason += (
                f" Equally suitable available options were {', '.join(eligible_options)}; "
                "VoiceOps did not choose among them."
            )
        if order["status"].casefold() == "in progress":
            reason += " The work order is already in progress; this proposal requires explicit supervisor review."
        safety_review = is_safety_related(order, request.text)
        if safety_review:
            reason += " Potential safety risk identified; human review is required."

        set_voice_confirmation(
            session["token_hash"],
            order["id"],
            proposed,
            session["actor"],
            reason,
        )
        response_text = (
            f"The {order['issue'].casefold()} on {format_location(order['location'])} is "
            f"{order['priority'].casefold()} priority, and {proposed} is available. "
            "Shall I request supervisor approval?"
        )
        if len(eligible_options) > 1:
            response_text += (
                f" {', '.join(eligible_options)} are equally available; you named {proposed}, "
                "so VoiceOps did not choose among them."
            )
        if order["status"].casefold() == "in progress":
            response_text += " This would change an in-progress assignment and will only proceed after supervisor review."
        if safety_review:
            response_text += (
                " This may involve a safety risk; do not attempt repairs based on VoiceOps. "
                "Please wait for supervisor review."
            )
        return {
            "intent": name,
            "response": response_text,
            "work_order_id": order["id"],
            "proposed_technician": proposed,
            "confirmation_required": True,
            "requires_human_review": safety_review,
        }

    if name in {"confirmation", "cancellation", "approval_status"}:
        _require_technician(session, request.technician)
    if name == "confirmation":
        approval, result = submit_voice_confirmation(session["token_hash"])
        if result == "created":
            return {
                "intent": "confirmation",
                "response": "Your request has been sent for supervisor approval.",
                "approval_request_id": approval["id"],
            }
        if result == "duplicate":
            return {
                "intent": "confirmation",
                "response": "An approval request for this exact work order and technician is already pending.",
                "approval_request_id": approval["id"],
            }
        if result == "technician_unavailable":
            return {
                "intent": "confirmation",
                "response": "That technician is no longer available. No approval request was sent; please start the request again.",
            }
        if result == "technician_has_active_assignment":
            return {
                "intent": "confirmation",
                "response": "That technician now has an active assignment. No approval request was sent; please start again.",
            }
        if result == "confirmation_expired":
            return {
                "intent": "confirmation",
                "response": "That confirmation expired. No request was sent; please repeat the full assignment request.",
            }
        if result == "already_assigned":
            return {
                "intent": "confirmation",
                "response": "The work order has changed and is already assigned to that technician. No request was sent.",
            }
        if result == "work_order_changed":
            return {
                "intent": "confirmation",
                "response": "The work order changed while you were confirming. No request was sent; please start again.",
            }
        return {
            "intent": "confirmation",
            "response": "There is no active assignment confirmation in this session. Please repeat the full request.",
        }
    if name == "cancellation":
        cancelled = cancel_voice_confirmation(session["token_hash"], session["actor"])
        return {
            "intent": "cancellation",
            "response": (
                "Okay, I cancelled that proposed assignment. No approval request was sent."
                if cancelled
                else "There is no pending assignment confirmation to cancel."
            ),
        }
    if name == "approval_status":
        requests = get_actor_approval_status(session["actor"])
        if not requests:
            response_text = "You don't have any approval requests yet."
        else:
            latest = requests[0]
            response_text = (
                f"Your request for {latest['issue']} on {latest['location']} "
                f"with {latest['proposed_technician']} is {latest['status'].casefold()}."
            )
            if latest["decision_reason"]:
                response_text += f" Supervisor note: {latest['decision_reason']}"
        return {"intent": "approval_status", "response": response_text}
    raise HTTPException(status_code=400, detail="Unsupported workflow intent.")


@app.post("/api/interpret")
def interpret_technician_request(
    request: InterpretationRequest,
    authorization: str | None = Header(default=None),
) -> dict:
    if not request.text.strip():
        raise HTTPException(status_code=422, detail="Please enter or say a request first.")

    technicians = list_technicians()
    technician = next(
        (person for person in technicians if person["name"].casefold() == request.technician.casefold()),
        None,
    )
    if technician is None:
        raise HTTPException(status_code=404, detail="Technician not found")

    work_orders = list_work_orders()
    workflow_intent = parse_workflow_intent(request.text, work_orders, technicians)
    if workflow_intent is not None:
        session = _session_from_header(authorization)
        return _handle_workflow_intent(workflow_intent, request, session, authorization)

    session = None
    if authorization:
        session = _session_from_header(authorization)
        if session["role"] == "technician":
            _require_technician(session, request.technician)
            technician_name = session["actor"]
        else:
            technician_name = request.technician
    else:
        technician_name = request.technician
    return interpret_request(request.text, technician_name, work_orders, technicians)
