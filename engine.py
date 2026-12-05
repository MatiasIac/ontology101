"""Typed library graph and a small, read-only graph-to-SQL query compiler."""

import re
import sqlite3
import unicodedata
import uuid
from contextlib import closing, contextmanager

from library_data import add_library_data


FIELDS = {
    "classes": ("label", "description"),
    "properties": ("label", "description", "source", "target"),
    "entities": ("label", "classId"),
    "facts": ("source", "property", "target"),
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS classes (
    id TEXT PRIMARY KEY, label TEXT NOT NULL UNIQUE, description TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS properties (
    id TEXT PRIMARY KEY, label TEXT NOT NULL, description TEXT NOT NULL,
    source TEXT NOT NULL REFERENCES classes(id), target TEXT NOT NULL REFERENCES classes(id),
    UNIQUE (source, label, target)
);
CREATE TABLE IF NOT EXISTS entities (
    id TEXT PRIMARY KEY, label TEXT NOT NULL, classId TEXT NOT NULL REFERENCES classes(id)
);
CREATE INDEX IF NOT EXISTS idx_entity_class ON entities(classId);
CREATE TABLE IF NOT EXISTS facts (
    id TEXT PRIMARY KEY, source TEXT NOT NULL REFERENCES entities(id),
    property TEXT NOT NULL REFERENCES properties(id), target TEXT NOT NULL REFERENCES entities(id),
    UNIQUE (source, property, target)
);
CREATE INDEX IF NOT EXISTS idx_fact_target ON facts(target, property);
"""

CLASSES = [
    ("work", "Work", "A distinct intellectual creation. All editions and copies of the same title share this work."),
    ("author", "Author", "A person credited with writing a work."),
    ("edition", "Edition", "A specific published version of a work, such as a particular paperback or hardcover."),
    ("copy", "Copy", "One physical item in the library's collection, identified by its own accession number."),
    ("branch", "Branch", "A library location that holds physical copies."),
    ("genre", "Genre", "A category used to group works by their literary form or subject."),
]
PROPERTIES = [
    ("written_by", "written by", "Connects a work to its author.", "work", "author"),
    ("edition_of", "edition of", "Identifies the work published in this edition.", "edition", "work"),
    ("copy_of", "copy of", "Identifies the edition embodied by a physical copy.", "copy", "edition"),
    ("held_at", "held at", "Records which branch holds a physical copy.", "copy", "branch"),
    ("has_genre", "has genre", "Assigns a literary category to a work.", "work", "genre"),
]


def _connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def _seed(db):
    db.executemany("INSERT INTO classes VALUES (?, ?, ?)", CLASSES)
    db.executemany("INSERT INTO properties VALUES (?, ?, ?, ?, ?)", PROPERTIES)
    # Copy holdings and editions are illustrative records for this fictional library.
    entities = [
        ("le_guin", "Ursula K. Le Guin", "author"),
        ("butler", "Octavia E. Butler", "author"),
        ("tolkien", "J. R. R. Tolkien", "author"),
        ("central", "Central Library", "branch"),
        ("riverside", "Riverside Branch", "branch"),
        ("hilltop", "Hilltop Branch", "branch"),
        ("fantasy", "Fantasy", "genre"),
        ("science_fiction", "Science Fiction", "genre"),
    ]
    works = [
        ("earthsea", "A Wizard of Earthsea", "le_guin", "fantasy"),
        ("left_hand", "The Left Hand of Darkness", "le_guin", "science_fiction"),
        ("kindred", "Kindred", "butler", "science_fiction"),
        ("parable", "Parable of the Sower", "butler", "science_fiction"),
        ("hobbit", "The Hobbit", "tolkien", "fantasy"),
    ]
    editions = [
        ("earthsea", "Paperback", ["central", "riverside"]),
        ("earthsea", "Hardcover", ["central"]),
        ("left_hand", "Paperback", ["hilltop", "central"]),
        ("kindred", "Paperback", ["riverside"]),
        ("parable", "Hardcover", ["hilltop"]),
        ("hobbit", "Hardcover", ["central", "hilltop"]),
    ]
    titles = {}
    facts = []
    for work, label, author, genre in works:
        titles[work] = label
        entities.append((work, label, "work"))
        facts.extend([(work, "written_by", author), (work, "has_genre", genre)])
    accession = 1001
    for work, form, branches in editions:
        edition = f"{work}_{form.lower()}"
        entities.append((edition, f"{titles[work]} · {form}", "edition"))
        facts.append((edition, "edition_of", work))
        for branch in branches:
            copy = f"copy_{accession}"
            entities.append((copy, f"Copy {accession}", "copy"))
            facts.extend([(copy, "copy_of", edition), (copy, "held_at", branch)])
            accession += 1
    db.executemany("INSERT INTO entities VALUES (?, ?, ?)", entities)
    db.executemany("INSERT INTO facts VALUES (?, ?, ?, ?)",
                   [(f"fact_{i}", *fact) for i, fact in enumerate(facts, start=1)])


def init_db(path):
    with closing(_connect(path)) as db, db:
        db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            _seed(db)
        if version < 2:
            add_library_data(db)
            db.execute("PRAGMA user_version = 2")


@contextmanager
def _read_snapshot(path, trace):
    with closing(_connect(path)) as db:
        statements = []
        if trace is not None:
            # SQLite suppresses exceptions inside trace callbacks. Deliver the
            # expanded statements in Python so subscriber failures propagate.
            db.set_trace_callback(statements.append)

        def flush_statements():
            while statements:
                trace("sqlite", "SQLite statement", statements.pop(0))

        def emit(stage, title, data):
            try:
                flush_statements()
                trace(stage, title, data)
            except BaseException:
                # Preserve the first delivery error while the transaction unwinds.
                db.set_trace_callback(None)
                statements.clear()
                raise

        try:
            with db:
                db.execute("BEGIN")
                yield db, emit if trace is not None else None
        finally:
            flush_statements()


def get_graph(path, trace=None):
    with _read_snapshot(path, trace) as (db, emit):
        graph = {kind: [dict(row) for row in db.execute(f"SELECT * FROM {kind} ORDER BY rowid")]
                 for kind in FIELDS}
        if emit:
            emit("ontology", "Loaded ontology snapshot", {kind: len(records) for kind, records in graph.items()})
        return graph


def _clean_string(value, name, limit, required=True):
    if not isinstance(value, str):
        raise ValueError(f"{name} must be text.")
    value = unicodedata.normalize("NFC", value.strip())
    if required and not value:
        raise ValueError(f"{name} is required.")
    if len(value) > limit:
        raise ValueError(f"{name} must be at most {limit} characters.")
    return value


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,95}", value):
        raise ValueError("IDs must be 1–96 lowercase letters, digits, underscores or hyphens, starting with a letter or digit.")
    return value


def _new_id(db, kind, data):
    if "id" in data:
        return _identifier(data["id"])
    if kind == "facts":
        return "fact_" + uuid.uuid4().hex[:12]
    label = _clean_string(data.get("label"), "label", 160)
    ascii_label = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_label.lower()).strip("_")[:78]
    if not slug:
        slug = "item_" + uuid.uuid4().hex[:12]
    if db.execute(f"SELECT 1 FROM {kind} WHERE id = ?", (slug,)).fetchone():
        slug += "_" + uuid.uuid4().hex[:8]
    return slug


def _record(db, kind, item_id):
    row = db.execute(f"SELECT * FROM {kind} WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        raise ValueError(f"Unknown {kind} ID: {item_id}.")
    return dict(row)


def _validate(db, kind, record, existing):
    if kind in ("classes", "properties"):
        record["description"] = _clean_string(record.get("description", ""), "description", 2000, required=False)
    if kind != "facts":
        record["label"] = _clean_string(record.get("label"), "label", 160)
    if kind == "properties":
        for field in ("source", "target"):
            _record(db, "classes", _identifier(record.get(field)))
        if existing and any(existing[field] != record[field] for field in ("source", "target")):
            if db.execute("SELECT 1 FROM facts WHERE property = ? LIMIT 1", (existing["id"],)).fetchone():
                raise ValueError("This relationship has facts. Its endpoint classes must stay compatible with them.")
    if kind == "entities":
        _record(db, "classes", _identifier(record.get("classId")))
        if existing and existing["classId"] != record["classId"]:
            if db.execute("SELECT 1 FROM facts WHERE source = ? OR target = ? LIMIT 1",
                          (existing["id"], existing["id"])).fetchone():
                raise ValueError("This record has facts. Its class must stay compatible with them.")
            if db.execute("SELECT 1 FROM inventory WHERE copy_id = ?", (existing["id"],)).fetchone():
                raise ValueError("This copy has an inventory record and must retain its copy class.")
    if kind == "facts":
        prop = _record(db, "properties", _identifier(record.get("property")))
        for field in ("source", "target"):
            entity = _record(db, "entities", _identifier(record.get(field)))
            if entity["classId"] != prop[field]:
                raise ValueError(f"The {field} of “{prop['label']}” must belong to class “{prop[field]}”.")


def _save(db, kind, data, existing_id=None):
    if not isinstance(kind, str) or kind not in FIELDS:
        raise ValueError("Unknown graph collection.")
    if not isinstance(data, dict) or data.keys() - set(("id", *FIELDS[kind])):
        raise ValueError(f"Unexpected fields for {kind}.")
    existing = None
    if existing_id is not None:
        existing = _record(db, kind, _identifier(existing_id))
        if "id" in data and data["id"] != existing_id:
            raise ValueError("The ID is permanent.")
    record = dict(existing or {})
    record.update(data)
    record["id"] = existing_id or _new_id(db, kind, data)
    _validate(db, kind, record, existing)
    fields = FIELDS[kind]
    values = [record[field] for field in fields]
    try:
        if existing:
            assignments = ", ".join(f"{field} = ?" for field in fields)
            db.execute(f"UPDATE {kind} SET {assignments} WHERE id = ?", [*values, existing_id])
        else:
            columns = ", ".join(("id", *fields))
            placeholders = ", ".join(["?"] * (len(fields) + 1))
            db.execute(f"INSERT INTO {kind} ({columns}) VALUES ({placeholders})", [record["id"], *values])
    except sqlite3.IntegrityError as exc:
        raise ValueError("A record with this ID, definition or fact already exists.") from exc
    return record


def _write(path, kind, data, existing_id=None):
    with closing(_connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        return _save(db, kind, data, existing_id)


def apply_draft(path, data):
    """Approve a connected class and property together, rechecking the live graph."""
    fields = {"classLabel", "classDescription", "relationshipLabel", "relationshipDescription",
              "existingClass", "direction"}
    if not isinstance(data, dict) or set(data) != fields:
        raise ValueError("A draft needs the class and relationship labels, descriptions, endpoint and direction.")
    if data["direction"] not in ("from_new", "to_new"):
        raise ValueError("Choose whether the relationship starts or ends at the new class.")
    with closing(_connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        endpoint = _record(db, "classes", _identifier(data["existingClass"]))["id"]
        label = _clean_string(data["classLabel"], "class label", 160)
        if any(row["label"].casefold() == label.casefold() for row in db.execute("SELECT label FROM classes")):
            raise ValueError("A class with this label already exists. Choose a different name.")
        new_class = _save(db, "classes", {
            "label": label,
            "description": _clean_string(data["classDescription"], "class description", 2000),
        })
        source, target = new_class["id"], endpoint
        if data["direction"] == "to_new":
            source, target = target, source
        prop = _save(db, "properties", {
            "label": data["relationshipLabel"],
            "description": _clean_string(data["relationshipDescription"], "relationship description", 2000),
            "source": source, "target": target,
        })
        return {"classId": new_class["id"], "propertyId": prop["id"]}


def create_item(path, kind, data):
    return _write(path, kind, data)


def update_item(path, kind, id, data):
    return _write(path, kind, data, existing_id=id)


def _position(value, length):
    if type(value) is not int or not 0 <= value < length:
        raise ValueError(f"A path position must be a whole number between 0 and {length - 1}.")
    return value


def execute_plan(path, plan, trace=None):
    """Walk a typed path and select or count distinct entities at one position."""
    if not isinstance(plan, dict) or plan.keys() - {"start", "steps", "filters", "select", "count"}:
        raise ValueError("The plan contains unsupported instructions.")
    start = _identifier(plan.get("start"))
    steps = plan.get("steps", [])
    filters = plan.get("filters", [])
    if not isinstance(steps, list) or len(steps) > 6:
        raise ValueError("A path may have at most six relationship steps.")
    if not isinstance(filters, list) or len(filters) > 8:
        raise ValueError("A path may have at most eight exact record filters.")
    select = _position(plan.get("select", len(steps)), len(steps) + 1)
    count = plan.get("count", False)
    if type(count) is not bool:
        raise ValueError("count must be true or false.")
    if trace is not None:
        trace("compiler", "Validated plan structure", {
            "start": start, "steps": len(steps), "filters": len(filters), "select": select, "count": count,
        })
    with _read_snapshot(path, trace) as (db, emit):
        start_class = _record(db, "classes", start)
        if emit:
            emit("compiler", "Validated starting class", {"position": 0, "class": start_class})
        classes = [start]
        joins, params = [], []
        for index, step in enumerate(steps):
            if not isinstance(step, dict) or step.keys() - {"property", "reverse"}:
                raise ValueError("Each step needs a property ID and optional reverse flag.")
            prop = _record(db, "properties", _identifier(step.get("property")))
            reverse = step.get("reverse", False)
            if type(reverse) is not bool:
                raise ValueError("reverse must be true or false.")
            enter, leave = ("target", "source") if reverse else ("source", "target")
            if classes[-1] != prop[enter]:
                raise ValueError(f"Cannot follow “{prop['label']}” from class “{classes[-1]}” in this direction.")
            classes.append(prop[leave])
            nxt = index + 1
            joins.append(f"JOIN facts f{nxt} ON f{nxt}.{enter} = n{index}.id AND f{nxt}.property = ?")
            joins.append(f"JOIN entities n{nxt} ON n{nxt}.id = f{nxt}.{leave}")
            params.append(prop["id"])
            if emit:
                emit("compiler", "Validated relationship step", {
                    "step": nxt, "property": prop["id"], "direction": "reverse" if reverse else "forward",
                    "fromClass": classes[index], "toClass": classes[nxt], "joins": joins[-2:],
                })
        conditions = ["n0.classId = ?"]
        params.append(start)
        for match in filters:
            if not isinstance(match, dict) or set(match) != {"at", "value"}:
                raise ValueError("Each filter needs a path position and an exact record label or ID.")
            at = _position(match["at"], len(classes))
            value = _clean_string(match["value"], "filter value", 160)
            # A stable ID always refers to that one record, even if somebody later
            # gives a different record a display label identical to the ID.
            by_id = db.execute("SELECT 1 FROM entities WHERE id = ? AND classId = ?",
                               (value, classes[at])).fetchone()
            field = "id" if by_id else "label"
            conditions.append(f"n{at}.{field} = ?")
            params.append(value)
            if emit:
                emit("compiler", "Resolved record filter", {
                    "position": at, "class": classes[at], "field": field, "value": value,
                    "condition": conditions[-1],
                })
        projection = (f"COUNT(DISTINCT n{select}.id) AS count" if count
                      else f"DISTINCT n{select}.id AS id, n{select}.label AS label")
        if emit:
            emit("compiler", "Selected output", {
                "position": select, "class": classes[select], "mode": "count" if count else "list",
                "projection": projection,
            })
        lines = [f"SELECT {projection}", "FROM entities n0", *joins, "WHERE " + "\n  AND ".join(conditions)]
        if not count:
            lines.append(f"ORDER BY n{select}.label, n{select}.id")
        sql = "\n".join(lines)
        if emit:
            emit("compiler", "Compiled SQL", {"sql": sql, "params": params})
        rows = [dict(row) for row in db.execute(sql, params)]
        if emit:
            emit("sqlite", "Query results", {"rowCount": len(rows), "rows": rows})
        return {"rows": rows, "sql": sql, "params": params, "path": classes}
