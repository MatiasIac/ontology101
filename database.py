"""Read the schema and paginated table contents of Forma's SQLite database."""

import math
import sqlite3
from contextlib import closing
from pathlib import Path


# Display columns for the foreign-key targets in the library schema.
LABEL_COLUMNS = {
    ("classes", "id"): "label",
    ("properties", "id"): "label",
    ("entities", "id"): "label",
    ("members", "member_id"): "display_name",
}


def _quoted(name):
    return '"' + name.replace('"', '""') + '"'


def _json_value(value):
    # Preserve SQLite values that a browser cannot represent as a JSON number.
    if isinstance(value, bytes):
        return "X'" + value.hex().upper() + "'"
    if isinstance(value, int) and abs(value) > 2**53 - 1:
        return str(value)
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    return value


def _table_schema(db, name):
    return db.execute("""
        SELECT name, type, pk FROM pragma_table_xinfo(?, 'main')
        WHERE hidden != 1 ORDER BY cid
    """, (name,)).fetchall()


def _metadata(db, name, schema):
    columns = [{"name": row["name"], "type": row["type"], "primaryKey": bool(row["pk"])}
               for row in schema]
    count = db.execute(f"SELECT COUNT(*) FROM main.{_quoted(name)}").fetchone()[0]
    return {"columns": columns, "rowCount": count}


def _linked_labels(db, table, rows):
    """Look up the referenced records for each column across this whole page."""
    labels = [{} for _ in rows]
    if not rows:
        return labels
    references = db.execute("""
        SELECT "from", "table", "to" FROM pragma_foreign_key_list(?, 'main')
        GROUP BY id HAVING COUNT(*) = 1
    """, (table,))
    for column, target, key in references:
        ref = (target, key)
        copy_reference = ref == ("inventory", "copy_id") or (
            table == "inventory" and column == "copy_id" and ref == ("entities", "id")
        )
        if copy_reference:
            # The catalog joins the current copy and work names. A missing title
            # still has a real copy label to display.
            lookup = """SELECT copy_id, CASE WHEN title IS NULL THEN copy
                              ELSE title || ' · ' || copy END
                        FROM main.library_catalog WHERE copy_id"""
        elif ref in LABEL_COLUMNS:
            lookup = f"SELECT {_quoted(key)}, {_quoted(LABEL_COLUMNS[ref])} FROM main.{_quoted(target)} WHERE {_quoted(key)}"
        else:
            continue
        values = {row[column] for row in rows if row[column] is not None}
        if not values:
            continue
        placeholders = ", ".join("?" for _ in values)
        names = dict(db.execute(f"{lookup} IN ({placeholders})", tuple(values)))
        for row, row_labels in zip(rows, labels):
            display = names.get(row[column])
            if display is not None:
                row_labels[column] = display
    return labels


def browse(path, table=None, offset=0, limit=50):
    if type(offset) is not int or not 0 <= offset <= 2**63 - 1:
        raise ValueError("offset must be a nonnegative SQLite integer.")
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("limit must be an integer between 1 and 200.")

    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")  # Keep the catalog, counts and rows on one snapshot.
        objects = dict(db.execute("""
            SELECT name, CASE WHEN type = 'view' THEN 'view' ELSE 'table' END
            FROM pragma_table_list
            WHERE schema = 'main' AND name NOT GLOB 'sqlite_*'
              AND (type IN ('table', 'virtual') OR (type = 'view' AND name = 'library_catalog'))
            ORDER BY name COLLATE NOCASE, name
        """))
        if table is None:
            return {"tables": [{"name": name, "kind": kind, **_metadata(db, name, _table_schema(db, name))}
                               for name, kind in objects.items()]}
        if table not in objects:
            raise KeyError("Unknown table.")

        schema = _table_schema(db, table)
        metadata = _metadata(db, table, schema)
        # Identifiers come from the catalog. Limit and offset are bound values.
        keys = sorted((row for row in schema if row["pk"]), key=lambda row: row["pk"])
        ordering = ", ".join(_quoted(row["name"]) for row in (keys or schema))
        if table == "library_catalog" and objects[table] == "view":
            ordering = "title IS NULL, title COLLATE NOCASE, copy_id"
        sql = f"SELECT * FROM main.{_quoted(table)} ORDER BY {ordering} LIMIT ? OFFSET ?"
        records = db.execute(sql, (limit, offset)).fetchall()
        labels = _linked_labels(db, table, records)
        rows = [{key: _json_value(row[key]) for key in row.keys()} for row in records]
        return {"table": table, "kind": objects[table], **metadata, "rows": rows,
                "linkedLabels": labels, "offset": offset, "limit": limit}
