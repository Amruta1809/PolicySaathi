"""Import PolicySaathi CSV datasets into PostgreSQL."""
from __future__ import annotations

from postgres_store import import_csv_data


def main() -> None:
    plan_count, ratio_count = import_csv_data()
    print(
        f"Imported {plan_count} health-plan records and "
        f"{ratio_count} insurer claim-ratio records into PostgreSQL."
    )


if __name__ == "__main__":
    main()
