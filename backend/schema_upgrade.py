"""
backend/schema_upgrade.py — bring an existing database up to the current models.

Base.metadata.create_all() makes missing TABLES but never adds new COLUMNS to a
table that already exists, so an older database (an old physio.db, or a
PostgreSQL database such as physiotrack made by an earlier version) fails with
errors like "no such column: sessions.session_uuid". This runs at server start,
after create_all, and adds each missing column (empty for existing rows) plus
its single-column index. It never drops or changes anything, so it is safe to
run every time.
"""
from sqlalchemy import inspect, text


def _column_sql(column, dialect):
    sql = f'"{column.name}" {column.type.compile(dialect=dialect)}'
    default = column.server_default
    if default is not None and hasattr(default, "arg"):
        value = default.arg.text if hasattr(default.arg, "text") else str(default.arg)
        sql += f" DEFAULT {value}"
        if not column.nullable:
            sql += " NOT NULL"
    return sql


def add_missing_columns(engine, metadata, log=print):
    """Returns the list of "table.column" names that were added."""
    added = []
    with engine.begin() as conn:
        inspector = inspect(conn)
        tables = set(inspector.get_table_names())
        for table in metadata.sorted_tables:
            if table.name not in tables:
                continue
            have = {c["name"] for c in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in have:
                    continue
                conn.execute(text(
                    f'ALTER TABLE "{table.name}" ADD COLUMN {_column_sql(column, conn.dialect)}'))
                added.append(f"{table.name}.{column.name}")
                for index in table.indexes:
                    if [c.name for c in index.columns] == [column.name]:
                        unique = "UNIQUE " if index.unique else ""
                        conn.execute(text(
                            f'CREATE {unique}INDEX IF NOT EXISTS "{index.name}" '
                            f'ON "{table.name}" ("{column.name}")'))
    for name in added:
        log(f"[startup] added missing column {name}")
    return added
