"""Bring an older local database up to the current models without losing data.

create_all() at server start makes missing TABLES but never adds new COLUMNS to
tables that already exist. Old databases (e.g. backend/physio.db made by an
earlier version) then fail with "no such column: sessions.session_uuid".

Run from the backend folder with the venv active, with uvicorn STOPPED:
    python add_missing_columns.py

Adds each missing column (empty for existing rows) and its index. Prints what it
did. Safe to run more than once.
"""
from dotenv import load_dotenv

load_dotenv()

from sqlalchemy import inspect, text  # noqa: E402

import models  # noqa: E402,F401  (registers every table on Base)
from database import Base, engine  # noqa: E402

try:  # the agent tables live in their own module
    import agents_integration  # noqa: F401
except Exception:
    pass


def column_sql(column, dialect):
    sql = f'"{column.name}" {column.type.compile(dialect=dialect)}'
    default = column.server_default
    if default is not None and hasattr(default, "arg"):
        value = default.arg.text if hasattr(default.arg, "text") else str(default.arg)
        sql += f" DEFAULT {value}"
        if not column.nullable:
            sql += " NOT NULL"
    return sql


def main():
    print("Database:", engine.url.render_as_string(hide_password=True))
    Base.metadata.create_all(engine)  # any missing tables
    added = 0
    with engine.begin() as conn:
        inspector = inspect(conn)
        tables = set(inspector.get_table_names())
        for table in Base.metadata.sorted_tables:
            if table.name not in tables:
                continue
            have = {c["name"] for c in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in have:
                    continue
                conn.execute(text(
                    f'ALTER TABLE "{table.name}" ADD COLUMN {column_sql(column, conn.dialect)}'))
                print(f"added column {table.name}.{column.name}")
                added += 1
                for index in table.indexes:
                    if [c.name for c in index.columns] == [column.name]:
                        unique = "UNIQUE " if index.unique else ""
                        conn.execute(text(
                            f'CREATE {unique}INDEX IF NOT EXISTS "{index.name}" '
                            f'ON "{table.name}" ("{column.name}")'))
                        print(f"  added index {index.name}")
    print(f"Done: {added} column(s) added." if added else "Nothing missing: the database is up to date.")


if __name__ == "__main__":
    main()
