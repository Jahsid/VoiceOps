import os
from pathlib import Path

from app.database import DEFAULT_DB_PATH, reset_demo_data


def main() -> int:
    db_path = Path(os.environ.get("DB_PATH", str(DEFAULT_DB_PATH)))
    print(f"WARNING: This will replace demo records in {db_path}.")
    print("Pending approvals, demo sessions, confirmation state, and audit history will be cleared.")
    if input('Type "RESET" to continue: ').strip() != "RESET":
        print("Reset cancelled; no data was changed.")
        return 0

    reset_demo_data()
    print("Demo data reset to the original seeded work orders and technicians.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
