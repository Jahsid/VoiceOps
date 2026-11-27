import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.database import get_work_order, initialize_database


class WorkOrderLookupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.temp_dir.name) / "test.db"
        self.db_path_patch = patch.dict(os.environ, {"DB_PATH": str(db_path)})
        self.db_path_patch.start()
        initialize_database()

    def tearDown(self) -> None:
        self.db_path_patch.stop()
        self.temp_dir.cleanup()

    def test_returns_seeded_work_order_details(self) -> None:
        work_order = get_work_order("T103")

        self.assertEqual(
            work_order,
            {
                "id": "T103",
                "issue": "Water leak",
                "location": "Floor 3",
                "priority": "High",
                "technician": None,
                "status": "Unassigned",
            },
        )

    def test_returns_none_for_unknown_work_order(self) -> None:
        self.assertIsNone(get_work_order("T999"))


if __name__ == "__main__":
    unittest.main()
