import re
import unicodedata
from collections.abc import Sequence


UNSUPPORTED_RESPONSE = (
    "I can help you check your current task, find an available technician, or look up a "
    "maintenance incident. Please try one of those requests."
)
NO_MATCH_RESPONSE = (
    "I couldn't find a matching work order in the current maintenance records. "
    "Please check the issue description and floor."
)
FLOOR_WORDS = {
    1: "one",
    2: "two",
    3: "three",
    4: "four",
    5: "five",
    6: "six",
    7: "seven",
    8: "eight",
    9: "nine",
    10: "ten",
}
FLOOR_NUMERALS = {
    "one": "1",
    "first": "1",
    "two": "2",
    "second": "2",
    "three": "3",
    "third": "3",
    "four": "4",
    "fourth": "4",
    "five": "5",
    "fifth": "5",
    "six": "6",
    "sixth": "6",
    "seven": "7",
    "seventh": "7",
    "eight": "8",
    "eighth": "8",
    "nine": "9",
    "ninth": "9",
    "ten": "10",
    "tenth": "10",
}


def normalize_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    normalized = re.sub(r"\bwhat['’]s\b", "what is", normalized)
    normalized = re.sub(r"\bwho['’]s\b", "who is", normalized)
    normalized = re.sub(
        r"\bfloor\s+(one|first|two|second|three|third|four|fourth|five|fifth|"
        r"six|sixth|seven|seventh|eight|eighth|nine|ninth|ten|tenth)\b",
        lambda match: f"floor {FLOOR_NUMERALS[match.group(1)]}",
        normalized,
    )
    normalized = re.sub(r"[^\w\s]", " ", normalized)
    return " ".join(normalized.split())


def _contains_phrase(text: str, phrase: str) -> bool:
    return bool(phrase) and f" {phrase} " in f" {text} "


def format_location(location: str) -> str:
    normalized = location.casefold()

    def spell_floor(match: re.Match[str]) -> str:
        floor_number = int(match.group(1))
        floor_name = FLOOR_WORDS.get(floor_number, match.group(1))
        return f"floor {floor_name}"

    return re.sub(r"\bfloor\s+(\d+)\b", spell_floor, normalized)


def _is_current_task_request(text: str) -> bool:
    phrases = (
        "what am i working on",
        "what is my task",
        "what is my current task",
        "what is my work order",
        "what is my current work order",
        "what is my assignment",
        "what is my current assignment",
        "my current task",
        "my current work order",
        "my current assignment",
        "show me my task",
        "show me my work order",
    )
    return any(_contains_phrase(text, phrase) for phrase in phrases)


def _is_availability_request(text: str) -> bool:
    phrases = (
        "who is available",
        "who are available",
        "is anyone available",
        "anyone available",
        "any technician available",
        "available technician",
        "which technician is available",
    )
    return any(_contains_phrase(text, phrase) for phrase in phrases)


def _looks_like_incident_request(text: str) -> bool:
    incident_cues = (
        "incident",
        "reported",
        "work order",
        "maintenance issue",
        "maintenance request",
        "broken",
        "leak",
        "repair",
    )
    if any(_contains_phrase(text, cue) for cue in incident_cues):
        return True
    return (
        _contains_phrase(text, "what should i do")
        or _contains_phrase(text, "what do i do")
    ) and bool(re.search(r"\bfloor\s+\d+\b", text))


def _is_confirmation(text: str) -> bool:
    return text in {
        "yes",
        "yes send it",
        "send it",
        "yes submit",
        "confirm",
        "confirm request",
        "okay send it",
        "ok send it",
        "yes please",
        "go ahead",
    }


def _is_cancellation(text: str) -> bool:
    return text in {
        "no",
        "no cancel",
        "cancel",
        "cancel it",
        "no cancel it",
        "no do not send",
        "do not send",
        "stop",
    }


def _is_approval_status_request(text: str) -> bool:
    phrases = (
        "approval status",
        "status of my approval",
        "status of my request",
        "what is the status of my request",
        "is my request approved",
        "did my request get approved",
        "has my request been approved",
        "was my request approved",
    )
    return any(_contains_phrase(text, phrase) for phrase in phrases)


def _match_assignment_order(text: str, work_orders: Sequence[dict]) -> list[dict]:
    matches = [
        order
        for order in work_orders
        if _contains_phrase(text, normalize_text(order.get("issue", "")))
    ]
    mentioned_floors = re.findall(r"\bfloor\s+\d+\b", text)
    if matches and mentioned_floors:
        matches = [
            order
            for order in matches
            if _contains_phrase(text, normalize_text(order.get("location", "")))
        ]
    return matches


def parse_workflow_intent(
    text: str,
    work_orders: Sequence[dict],
    technicians: Sequence[dict],
) -> dict | None:
    normalized = normalize_text(text)
    if not normalized:
        return None

    if _is_confirmation(normalized):
        return {"intent": "confirmation"}
    if _is_cancellation(normalized):
        return {"intent": "cancellation"}
    if _is_approval_status_request(normalized):
        return {"intent": "approval_status"}

    assignment_cues = ("assign", "reassign", "request approval")
    if not any(_contains_phrase(normalized, cue) for cue in assignment_cues):
        return None

    matches = _match_assignment_order(normalized, work_orders)
    if not matches:
        return {
            "intent": "assignment_request",
            "response": "I couldn't identify the work order. Please include its issue description and floor.",
        }
    if len(matches) > 1:
        return {
            "intent": "assignment_request",
            "response": "I found more than one matching work order. Please include the floor so I can identify the exact task.",
        }

    order = matches[0]
    proposed = [
        person["name"]
        for person in technicians
        if _contains_phrase(normalized, normalize_text(person["name"]))
    ]
    if len(proposed) > 1:
        return {
            "intent": "assignment_request",
            "response": "I heard more than one technician. Please name the single technician you want to propose.",
        }
    if not proposed:
        return {
            "intent": "assignment_request",
            "work_order_id": order["id"],
            "response": "Please name the technician you want to propose for supervisor approval.",
        }
    return {
        "intent": "assignment_request",
        "work_order_id": order["id"],
        "proposed_technician": proposed[0],
    }


def is_safety_related(order: dict, request_text: str = "") -> bool:
    description = normalize_text(
        f"{order.get('issue', '')} {order.get('location', '')} {request_text}"
    )
    risk_phrases = (
        "electrical hazard",
        "electrical",
        "electric shock",
        "exposed wire",
        "live wire",
        "high voltage",
        "sparking",
        "gas leak",
        "fuel leak",
        "chemical spill",
        "carbon monoxide",
        "active flood",
        "active flooding",
        "flooding",
        "flood",
        "structural collapse",
        "structural damage",
        "broken glass",
        "confined space",
        "unsafe condition",
        "hazard",
        "fire",
        "smoke",
        "injury",
    )
    return any(_contains_phrase(description, phrase) for phrase in risk_phrases)


def _current_task_response(technician: str, work_orders: Sequence[dict]) -> dict:
    assigned = [
        order
        for order in work_orders
        if (order.get("technician") or "").casefold() == technician.casefold()
        and order.get("status", "").casefold() in {"in progress", "pending"}
    ]
    current = next(
        (order for order in assigned if order["status"].casefold() == "in progress"),
        None,
    )
    if current:
        response = (
            f"{technician}, you are working on {current['issue']} on "
            f"{format_location(current['location'])}. Its priority is "
            f"{current['priority'].casefold()}."
        )
        return {"intent": "current_task", "response": response, "work_order_id": current["id"]}

    pending = assigned[0] if assigned else None
    if pending:
        response = (
            f"{technician}, your next assigned task is {pending['issue']} on "
            f"{format_location(pending['location'])}. Its priority is "
            f"{pending['priority'].casefold()}."
        )
        return {"intent": "current_task", "response": response, "work_order_id": pending["id"]}

    return {
        "intent": "current_task",
        "response": f"{technician}, you don't have an active work order right now.",
        "work_order_id": None,
    }


def _available_technician_response(technicians: Sequence[dict]) -> dict:
    available = next(
        (
            technician
            for technician in technicians
            if technician.get("availability", "").casefold() == "available"
        ),
        None,
    )
    response = (
        f"{available['name']} is currently available."
        if available
        else "No technicians are currently available."
    )
    return {
        "intent": "available_technician",
        "response": response,
        "technician": available["name"] if available else None,
    }


def _incident_response(text: str, work_orders: Sequence[dict], technicians: Sequence[dict]) -> dict:
    matches = [
        order
        for order in work_orders
        if _contains_phrase(text, normalize_text(order.get("issue", "")))
    ]

    mentioned_floors = re.findall(r"\bfloor\s+\d+\b", text)
    if matches and mentioned_floors:
        matches = [
            order
            for order in matches
            if _contains_phrase(text, normalize_text(order.get("location", "")))
        ]

    if not matches:
        return {"intent": "incident_lookup", "response": NO_MATCH_RESPONSE, "work_order_id": None}

    if len(matches) > 1:
        return {
            "intent": "incident_lookup",
            "response": "I found more than one matching work order. Please include the floor so I can identify the right incident.",
            "work_order_id": None,
        }

    order = matches[0]
    available = next(
        (
            technician
            for technician in technicians
            if technician.get("availability", "").casefold() == "available"
        ),
        None,
    )
    priority = order["priority"].casefold()
    issue = order["issue"].casefold()
    location = format_location(order["location"])
    availability_response = (
        f"{available['name']} is available."
        if available
        else "No technician is currently available."
    )
    response = (
        f"There is already a {priority}-priority {issue} reported on {location}. "
        f"{availability_response} I recommend requesting supervisor approval before "
        "assigning the task."
    )
    return {
        "intent": "incident_lookup",
        "response": response,
        "work_order_id": order["id"],
        "technician": available["name"] if available else None,
    }


def interpret_request(
    text: str,
    technician: str,
    work_orders: Sequence[dict],
    technicians: Sequence[dict],
) -> dict:
    normalized = normalize_text(text)
    if not normalized:
        return {"intent": "unsupported", "response": UNSUPPORTED_RESPONSE}

    if _is_current_task_request(normalized):
        return _current_task_response(technician, work_orders)

    if _is_availability_request(normalized):
        return _available_technician_response(technicians)

    if _looks_like_incident_request(normalized) or any(
        _contains_phrase(normalized, normalize_text(order.get("issue", "")))
        for order in work_orders
    ):
        return _incident_response(normalized, work_orders, technicians)

    return {"intent": "unsupported", "response": UNSUPPORTED_RESPONSE}
