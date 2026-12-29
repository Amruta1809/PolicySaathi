"""PostgreSQL storage for PolicySaathi's structured CSV datasets."""
from __future__ import annotations

import os
import re
from pathlib import Path

import pandas as pd
import psycopg
from psycopg import sql
from psycopg.rows import dict_row

PLAN_FILES = (
    "health_plans.csv",
    "health_plans_8_lakh.csv",
    "health_plans_10_lakh.csv",
)
CLAIM_RATIOS_FILE = "insurer_claim_settled_ratios.csv"
PLANS_TABLE = "policysaathi_plans"
CLAIM_RATIOS_TABLE = "policysaathi_claim_settled_ratios"
CLAIM_RATIO_COLUMNS = {
    "claim_settled_ratio_2025_26",
    "claim_settled_ratio_2024_25",
}
IDENTIFIER_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


def _database_url(database_url: str | None) -> str:
    url = (database_url or os.getenv("DATABASE_URL", "")).strip()
    if not url:
        raise RuntimeError(
            "Set DATABASE_URL to your PostgreSQL connection string before using the app."
        )
    return url


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, object]]]:
    if not path.is_file():
        raise FileNotFoundError(f"Required dataset was not found: {path}")
    frame = pd.read_csv(path, dtype=str)
    columns = [str(column) for column in frame.columns]
    if any(not IDENTIFIER_PATTERN.fullmatch(column) for column in columns):
        raise ValueError(f"CSV contains an invalid PostgreSQL column name: {path.name}")
    if {"source_file", "source_order", "row_number"}.intersection(columns):
        raise ValueError(f"CSV uses a reserved database column name: {path.name}")
    records = (
        frame.astype(object)
        .where(pd.notna(frame), None)
        .to_dict(orient="records")
    )
    return columns, records


def _create_table(
    cursor: psycopg.Cursor,
    table_name: str,
    columns: list[str],
    *,
    plan_table: bool,
) -> None:
    definitions = [
        sql.SQL("{} TEXT").format(sql.Identifier(column))
        for column in columns
    ]
    if not plan_table:
        for column in CLAIM_RATIO_COLUMNS.intersection(columns):
            definitions[columns.index(column)] = sql.SQL(
                "{} DOUBLE PRECISION"
            ).format(sql.Identifier(column))
    metadata = (
        [
            sql.SQL("source_file TEXT NOT NULL"),
            sql.SQL("source_order INTEGER NOT NULL"),
            sql.SQL("row_number INTEGER NOT NULL"),
            sql.SQL("PRIMARY KEY (source_file, row_number)"),
        ]
        if plan_table
        else [
            sql.SQL("row_number INTEGER NOT NULL PRIMARY KEY"),
        ]
    )
    cursor.execute(
        sql.SQL("CREATE TABLE IF NOT EXISTS {} ({})").format(
            sql.Identifier(table_name),
            sql.SQL(", ").join([*metadata[:-1], *definitions, metadata[-1]]),
        )
    )

    cursor.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = current_schema() AND table_name = %s
        """,
        (table_name,),
    )
    actual_columns = {row[0] for row in cursor.fetchall()}
    expected_columns = set(columns)
    expected_columns.add("row_number")
    if plan_table:
        expected_columns.update(("source_file", "source_order"))
    if actual_columns != expected_columns:
        raise RuntimeError(
            f"Existing table {table_name} has a different schema. "
            "Resolve the schema mismatch before importing data."
        )


def import_csv_data(database_url: str | None = None) -> tuple[int, int]:
    """Create the app tables and replace their contents from the four CSV files."""
    url = _database_url(database_url)
    data_directory = Path(__file__).parent
    plan_data = [
        (filename, *_read_csv(data_directory / filename))
        for filename in PLAN_FILES
    ]
    plan_columns = plan_data[0][1]
    if any(columns != plan_columns for _, columns, _ in plan_data[1:]):
        raise ValueError("All health-plan CSV files must have the same columns.")
    ratio_columns, ratio_records = _read_csv(data_directory / CLAIM_RATIOS_FILE)

    plan_count = sum(len(records) for _, _, records in plan_data)
    with psycopg.connect(url) as connection:
        with connection.cursor() as cursor:
            _create_table(cursor, PLANS_TABLE, plan_columns, plan_table=True)
            _create_table(
                cursor,
                CLAIM_RATIOS_TABLE,
                ratio_columns,
                plan_table=False,
            )
            cursor.execute(
                sql.SQL("TRUNCATE TABLE {}, {}").format(
                    sql.Identifier(PLANS_TABLE),
                    sql.Identifier(CLAIM_RATIOS_TABLE),
                )
            )

            plan_insert_columns = [
                "source_file",
                "source_order",
                "row_number",
                *plan_columns,
            ]
            plan_insert = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                sql.Identifier(PLANS_TABLE),
                sql.SQL(", ").join(
                    sql.Identifier(column) for column in plan_insert_columns
                ),
                sql.SQL(", ").join(sql.Placeholder() for _ in plan_insert_columns),
            )
            for source_order, (filename, _, records) in enumerate(plan_data):
                cursor.executemany(
                    plan_insert,
                    (
                        (
                            filename,
                            source_order,
                            row_number,
                            *(record[column] for column in plan_columns),
                        )
                        for row_number, record in enumerate(records, start=1)
                    ),
                )

            ratio_insert_columns = ["row_number", *ratio_columns]
            ratio_insert = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                sql.Identifier(CLAIM_RATIOS_TABLE),
                sql.SQL(", ").join(
                    sql.Identifier(column) for column in ratio_insert_columns
                ),
                sql.SQL(", ").join(sql.Placeholder() for _ in ratio_insert_columns),
            )
            cursor.executemany(
                ratio_insert,
                (
                    (row_number, *(record[column] for column in ratio_columns))
                    for row_number, record in enumerate(ratio_records, start=1)
                ),
            )
    return plan_count, len(ratio_records)


def load_plan_tables(
    database_url: str | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Read the imported plan and insurer-ratio tables."""
    url = _database_url(database_url)
    try:
        with psycopg.connect(url, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    sql.SQL(
                        "SELECT * FROM {} ORDER BY source_order, row_number"
                    ).format(sql.Identifier(PLANS_TABLE))
                )
                plans = pd.DataFrame(
                    cursor.fetchall(),
                    columns=[column.name for column in cursor.description],
                )
                cursor.execute(
                    sql.SQL("SELECT * FROM {} ORDER BY row_number").format(
                        sql.Identifier(CLAIM_RATIOS_TABLE)
                    )
                )
                ratios = pd.DataFrame(
                    cursor.fetchall(),
                    columns=[column.name for column in cursor.description],
                )
    except psycopg.errors.UndefinedTable as error:
        raise RuntimeError(
            "PolicySaathi's PostgreSQL tables are missing. "
            "Run `python migrate_to_postgres.py` to import the CSV datasets."
        ) from error
    return plans, ratios
