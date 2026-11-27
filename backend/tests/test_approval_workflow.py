import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from app.database import (
    create_recommendations,
    get_connection,
    get_work_order,
    initialize_database,
    list_approval_requests,
    list_audit_events,
    list_technicians,
    list_work_orders,
    reset_demo_data,
)
from app.main import (
    ApprovalCreateRequest,
    ApprovalDecisionRequest,
    DemoSessionRequest,
    InterpretationRequest,
    approve_request,
    get_approval_requests,
    interpret_technician_request,
    open_demo_session,
    reject_request,
    request_approval,
)
from app.interpreter import is_safety_related
from app.reset_demo import main as reset_demo_main


class ApprovalWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.temp_dir.name) / "workflow.db"
        self.db_path_patch = patch.dict(os.environ, {"DB_PATH": str(db_path)})
        self.db_path_patch.start()
        initialize_database()
        self.technician_token = open_demo_session(DemoSessionRequest(role="technician", actor="Ravi"))[
            "access_token"
        ]
        self.supervisor_token = open_demo_session(
            DemoSessionRequest(role="supervisor", actor="Supervisor")
        )["access_token"]

    def tearDown(self) -> None:
        self.db_path_patch.stop()
        self.temp_dir.cleanup()

    def _voice(self, text: str) -> dict:
        return interpret_technician_request(
            InterpretationRequest(text=text, technician="Ravi"),
            f"Bearer {self.technician_token}",
        )

    def _request_approval(self) -> dict:
        self._voice("Assign the water leak on floor three to Imran.")
        self._voice("Yes, send it.")
        return list_approval_requests()[0]

    def test_voice_confirmation_creates_request_then_approval_updates_records_and_audit(self) -> None:
        proposal = self._voice("Assign the water leak on floor three to Imran.")
        self.assertEqual(proposal["intent"], "assignment_request")
        self.assertEqual(proposal["work_order_id"], "T103")
        self.assertTrue(proposal["confirmation_required"])
        self.assertIn("high priority, and Imran is available", proposal["response"])
        self.assertEqual(list_approval_requests(), [])

    def test_expired_confirmation_cannot_submit(self) -> None:
        self._voice("Assign the water leak to Imran.")
        with get_connection() as connection:
            connection.execute(
                "UPDATE voice_confirmations SET expires_at = '2000-01-01T00:00:00+00:00'"
            )
        expired = self._voice("Yes, send it.")
        self.assertIn("confirmation expired", expired["response"].lower())
        self.assertEqual(list_approval_requests(), [])

    def test_expired_demo_session_cannot_confirm(self) -> None:
        self._voice("Assign the water leak to Imran.")
        with get_connection() as connection:
            connection.execute("UPDATE demo_sessions SET expires_at = '2000-01-01T00:00:00+00:00'")
        with self.assertRaises(HTTPException) as expired:
            self._voice("Yes, send it.")
        self.assertEqual(expired.exception.status_code, 401)
        self.assertEqual(list_approval_requests(), [])

    def test_no_available_technician_escalates_without_confirmation(self) -> None:
        with get_connection() as connection:
            connection.execute("UPDATE technicians SET availability = 'Busy' WHERE name = 'Imran'")
        result = self._voice("Assign the water leak on floor three to Imran.")
        self.assertIn("not currently available", result["response"])
        self.assertIn("escalate to a supervisor", result["response"])
        self.assertEqual(list_approval_requests(), [])
        self.assertEqual(create_recommendations()[0]["eligible_technicians"], [])
        self.assertTrue(create_recommendations()[0]["requires_supervisor_escalation"])

    def test_safety_risk_requires_human_review_without_repair_instructions(self) -> None:
        result = self._voice(
            "Assign the water leak on floor three to Imran. There is active flooding."
        )
        self.assertTrue(result["requires_human_review"])
        self.assertIn("do not attempt repairs", result["response"])
        self.assertTrue(is_safety_related({"issue": "Exposed electrical wire"}))
        self.assertFalse(is_safety_related({"issue": "Water leak"}))

        submitted = self._voice("Yes, send it.")
        self.assertEqual(submitted["response"], "Your request has been sent for supervisor approval.")
        pending = get_approval_requests(f"Bearer {self.supervisor_token}")
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["requested_by"], "Ravi")
        self.assertEqual(pending[0]["proposed_technician"], "Imran")
        self.assertEqual(pending[0]["priority"], "High")

        approved = approve_request(
            pending[0]["id"],
            ApprovalDecisionRequest(),
            f"Bearer {self.supervisor_token}",
        )
        self.assertEqual(approved["status"], "Approved")
        self.assertEqual(get_work_order("T103")["technician"], "Imran")
        self.assertEqual(get_work_order("T103")["status"], "Pending")
        availability = {person["name"]: person["availability"] for person in list_technicians()}
        self.assertEqual(availability["Imran"], "Busy")
        self.assertEqual(
            [event["event_type"] for event in list_audit_events()[:2]],
            ["approval_approved", "approval_requested"],
        )
        self.assertIn("is approved", self._voice("What is the status of my request?")["response"])

    def test_spoken_cancellation_discards_confirmation(self) -> None:
        self._voice("Assign the water leak to Imran.")
        cancelled = self._voice("No, cancel.")
        self.assertIn("No approval request was sent", cancelled["response"])
        confirmed_after_cancel = self._voice("Yes, send it.")
        self.assertIn("no active assignment confirmation", confirmed_after_cancel["response"].lower())
        self.assertEqual(list_approval_requests(), [])

    def test_rejection_keeps_assignment_unchanged_and_is_audited(self) -> None:
        request = self._request_approval()
        rejected = reject_request(
            request["id"],
            ApprovalDecisionRequest(reason="Keep the current staffing plan."),
            f"Bearer {self.supervisor_token}",
        )
        self.assertEqual(rejected["status"], "Rejected")
        self.assertEqual(rejected["decision_reason"], "Keep the current staffing plan.")
        self.assertIsNone(get_work_order("T103")["technician"])
        self.assertEqual(list_audit_events()[0]["event_type"], "approval_rejected")

    def test_duplicate_requests_and_repeated_decisions_are_blocked(self) -> None:
        request = self._request_approval()
        self._voice("Assign the water leak on floor three to Imran.")
        duplicate = self._voice("Yes, send it.")
        self.assertIn("already pending", duplicate["response"])
        self.assertEqual(len(list_approval_requests()), 1)

        approve_request(
            request["id"],
            ApprovalDecisionRequest(),
            f"Bearer {self.supervisor_token}",
        )
        with self.assertRaises(HTTPException) as repeated:
            approve_request(
                request["id"],
                ApprovalDecisionRequest(),
                f"Bearer {self.supervisor_token}",
            )
        self.assertEqual(repeated.exception.status_code, 409)
        self.assertEqual(len(list_approval_requests()), 1)

    def test_unavailable_technician_is_rejected(self) -> None:
        with get_connection() as connection:
            connection.execute("UPDATE technicians SET availability = 'Busy' WHERE name = 'Imran'")
        result = self._voice("Assign the water leak on floor three to Imran.")
        self.assertIn("not currently available", result["response"])
        with self.assertRaises(HTTPException) as unavailable:
            request_approval(
                ApprovalCreateRequest(work_order_id="T103", proposed_technician="Imran"),
                f"Bearer {self.technician_token}",
            )
        self.assertEqual(unavailable.exception.status_code, 409)
        self.assertEqual(list_approval_requests(), [])

    def test_create_endpoint_requires_the_matching_voice_confirmation(self) -> None:
        with self.assertRaises(HTTPException) as missing:
            request_approval(
                ApprovalCreateRequest(work_order_id="T103", proposed_technician="Imran"),
                f"Bearer {self.technician_token}",
            )
        self.assertEqual(missing.exception.status_code, 409)

        self._voice("Assign the water leak on floor three to Imran.")
        with self.assertRaises(HTTPException) as mismatched:
            request_approval(
                ApprovalCreateRequest(work_order_id="T102", proposed_technician="Imran"),
                f"Bearer {self.technician_token}",
            )
        self.assertEqual(mismatched.exception.status_code, 409)
        self.assertEqual(list_approval_requests(), [])
        submitted = request_approval(
            ApprovalCreateRequest(work_order_id="T103", proposed_technician="Imran"),
            f"Bearer {self.technician_token}",
        )
        self.assertEqual(submitted["work_order_id"], "T103")

    def test_approval_revalidates_technician_availability(self) -> None:
        request = self._request_approval()
        with get_connection() as connection:
            connection.execute("UPDATE technicians SET availability = 'Busy' WHERE name = 'Imran'")
        with self.assertRaises(HTTPException) as unavailable:
            approve_request(
                request["id"],
                ApprovalDecisionRequest(),
                f"Bearer {self.supervisor_token}",
            )
        self.assertEqual(unavailable.exception.status_code, 409)
        self.assertIsNone(get_work_order("T103")["technician"])
        self.assertEqual(list_approval_requests()[0]["status"], "Pending")
        self.assertEqual(list_audit_events()[0]["event_type"], "approval_revalidation_failed")

    def test_approval_is_revalidated_if_work_order_changes(self) -> None:
        request = self._request_approval()
        with get_connection() as connection:
            connection.execute("UPDATE work_orders SET status = 'In Progress' WHERE id = 'T103'")
        with self.assertRaises(HTTPException) as changed:
            approve_request(
                request["id"],
                ApprovalDecisionRequest(),
                f"Bearer {self.supervisor_token}",
            )
        self.assertEqual(changed.exception.status_code, 409)
        self.assertEqual(list_approval_requests()[0]["status"], "Pending")
        self.assertIsNone(get_work_order("T103")["technician"])

    def test_technician_cannot_approve(self) -> None:
        request = self._request_approval()
        with self.assertRaises(HTTPException) as unauthorized:
            approve_request(
                request["id"],
                ApprovalDecisionRequest(),
                f"Bearer {self.technician_token}",
            )
        self.assertEqual(unauthorized.exception.status_code, 403)
        with self.assertRaises(HTTPException) as hidden:
            get_approval_requests(f"Bearer {self.technician_token}")
        self.assertEqual(hidden.exception.status_code, 403)

    def test_ambiguous_work_order_does_not_create_confirmation(self) -> None:
        with get_connection() as connection:
            connection.execute(
                """
                INSERT INTO work_orders (id, issue, location, priority, technician, status)
                VALUES ('T104', 'Water leak', 'Floor 4', 'Medium', NULL, 'Unassigned')
                """
            )
        result = self._voice("Assign the water leak to Imran.")
        self.assertIn("more than one matching work order", result["response"])
        self.assertEqual(list_approval_requests(), [])
        with get_connection() as connection:
            count = connection.execute("SELECT COUNT(*) FROM voice_confirmations").fetchone()[0]
        self.assertEqual(count, 0)

    def test_recommendations_prioritize_high_work_and_report_ties(self) -> None:
        with get_connection() as connection:
            connection.execute(
                "INSERT INTO technicians (name, availability) VALUES ('Nisha', 'Available')"
            )
        recommendations = create_recommendations()
        self.assertEqual(
            [item["work_order_id"] for item in recommendations],
            ["T103", "T101", "T102"],
        )
        high_priority = recommendations[0]
        self.assertEqual(high_priority["eligible_technicians"], ["Imran", "Nisha"])
        self.assertIsNone(high_priority["recommended_technician"])
        self.assertIn("equally available", high_priority["reason"])
        self.assertEqual(recommendations[1]["eligible_technicians"], [])
        self.assertIn("in progress", recommendations[1]["reason"])

    def test_assignment_prompt_explains_tied_candidates_without_replacing_explicit_choice(self) -> None:
        with get_connection() as connection:
            connection.execute(
                "INSERT INTO technicians (name, availability) VALUES ('Nisha', 'Available')"
            )
        result = self._voice("Assign the water leak on floor three to Imran.")
        self.assertIn("Imran, Nisha are equally available", result["response"])
        self.assertEqual(result["proposed_technician"], "Imran")

    def test_approval_persists_after_database_reinitialization(self) -> None:
        request = self._request_approval()
        initialize_database()
        self.assertEqual(list_approval_requests()[0]["id"], request["id"])
        self.assertEqual(get_work_order("T103")["technician"], None)

    def test_demo_reset_restores_seeds_and_clears_workflow_history(self) -> None:
        self._request_approval()
        with get_connection() as connection:
            connection.execute(
                """
                INSERT INTO work_orders (id, issue, location, priority, technician, status)
                VALUES ('T104', 'Extra task', 'Floor 4', 'Low', NULL, 'Unassigned')
                """
            )
            connection.execute(
                "INSERT INTO technicians (name, availability) VALUES ('Nisha', 'Available')"
            )
            connection.execute("UPDATE work_orders SET priority = 'Urgent' WHERE id = 'T101'")
            connection.execute("UPDATE technicians SET availability = 'Busy' WHERE name = 'Imran'")

        reset_demo_data()

        self.assertEqual(
            list_work_orders(),
            [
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
            ],
        )
        self.assertEqual(
            list_technicians(),
            [
                {"name": "Asha", "availability": "Busy"},
                {"name": "Imran", "availability": "Available"},
                {"name": "Ravi", "availability": "Busy"},
            ],
        )
        self.assertEqual(list_approval_requests(), [])
        self.assertEqual(list_audit_events(), [])
        with get_connection() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM demo_sessions").fetchone()[0], 0)
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM voice_confirmations").fetchone()[0],
                0,
            )

    @patch("app.reset_demo.reset_demo_data")
    @patch("builtins.input", return_value="reset")
    def test_demo_reset_requires_exact_confirmation(self, _input, reset):
        self.assertEqual(reset_demo_main(), 0)
        reset.assert_not_called()

    @patch("app.reset_demo.reset_demo_data")
    @patch("builtins.input", return_value="RESET\r")
    def test_demo_reset_runs_after_exact_confirmation(self, _input, reset):
        self.assertEqual(reset_demo_main(), 0)
        reset.assert_called_once_with()

    def test_demo_session_endpoint_does_not_accept_unknown_identity(self) -> None:
        with self.assertRaises(HTTPException) as unknown:
            open_demo_session(DemoSessionRequest(role="technician", actor="Not a technician"))
        self.assertEqual(unknown.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
