import unittest

from app.interpreter import UNSUPPORTED_RESPONSE, interpret_request


WORK_ORDERS = [
    {
        "id": "T101",
        "issue": "AC repair",
        "location": "Floor 2",
        "priority": "Medium",
        "technician": "Ravi",
        "status": "In Progress",
    },
    {
        "id": "T102",
        "issue": "Broken light",
        "location": "Floor 1",
        "priority": "Low",
        "technician": "Asha",
        "status": "Pending",
    },
    {
        "id": "T103",
        "issue": "Water leak",
        "location": "Floor 3",
        "priority": "High",
        "technician": None,
        "status": "Unassigned",
    },
]

TECHNICIANS = [
    {"name": "Ravi", "availability": "Busy"},
    {"name": "Asha", "availability": "Busy"},
    {"name": "Imran", "availability": "Available"},
]


class InterpreterTests(unittest.TestCase):
    def interpret(self, text: str, technician: str = "Ravi", **data: list[dict]) -> dict:
        return interpret_request(
            text,
            technician,
            data.get("work_orders", WORK_ORDERS),
            data.get("technicians", TECHNICIANS),
        )

    def test_current_task_uses_assigned_order_values(self) -> None:
        result = self.interpret("What am I working on?")

        self.assertEqual(result["intent"], "current_task")
        self.assertEqual(
            result["response"],
            "Ravi, you are working on AC repair on floor two. Its priority is medium.",
        )
        self.assertEqual(result["work_order_id"], "T101")

    def test_available_technician_uses_availability_records(self) -> None:
        result = self.interpret("Who's available?")

        self.assertEqual(result["intent"], "available_technician")
        self.assertEqual(result["response"], "Imran is currently available.")

    def test_available_request_reports_when_no_one_is_available(self) -> None:
        result = self.interpret("Who is available?", technicians=[])

        self.assertEqual(result["response"], "No technicians are currently available.")

    def test_current_task_reports_when_technician_has_no_assignment(self) -> None:
        result = self.interpret("What am I working on?", work_orders=[])

        self.assertEqual(
            result["response"],
            "Ravi, you don't have an active work order right now.",
        )

    def test_incident_lookup_uses_matching_work_order_and_live_values(self) -> None:
        changed_order = {
            **WORK_ORDERS[2],
            "priority": "Critical",
            "location": "Floor 4",
        }
        result = self.interpret(
            "There is a water leak on floor four. What should I do?",
            work_orders=[*WORK_ORDERS[:2], changed_order],
        )

        self.assertEqual(result["intent"], "incident_lookup")
        self.assertEqual(result["work_order_id"], "T103")
        self.assertEqual(
            result["response"],
            "There is already a critical-priority water leak reported on floor four. "
            "Imran is available. I recommend requesting supervisor approval before "
            "assigning the task.",
        )

    def test_incident_without_matching_record_asks_for_clarifying_details(self) -> None:
        result = self.interpret("There is a water leak on floor nine. What should I do?")

        self.assertEqual(result["intent"], "incident_lookup")
        self.assertIsNone(result["work_order_id"])
        self.assertIn("couldn't find a matching work order", result["response"])

    def test_unsupported_and_empty_requests_use_safe_fallback(self) -> None:
        for text in ("What's the weather?", "", "tell me a joke"):
            with self.subTest(text=text):
                result = self.interpret(text)
                self.assertEqual(result["intent"], "unsupported")
                self.assertEqual(result["response"], UNSUPPORTED_RESPONSE)


if __name__ == "__main__":
    unittest.main()
