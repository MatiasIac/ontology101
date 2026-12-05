"""Inventory and circulation records for Forma's fictional library."""

CATALOG_VIEW = """
CREATE VIEW library_catalog AS
WITH copy_editions AS (
    SELECT f.source AS copy_id, e.id AS edition_id, e.label AS edition
    FROM facts f JOIN entities e ON e.id = f.target
    WHERE f.property = 'copy_of' AND e.classId = 'edition'
), copy_works AS (
    SELECT ce.copy_id, w.id AS work_id, w.label AS title
    FROM copy_editions ce
    JOIN facts f ON f.source = ce.edition_id AND f.property = 'edition_of'
    JOIN entities w ON w.id = f.target AND w.classId = 'work'
), catalog_labels(copy_id, role, label) AS (
    SELECT copy_id, 'edition', edition FROM copy_editions
    UNION
    SELECT copy_id, 'title', title FROM copy_works
    UNION
    SELECT cw.copy_id, 'author', a.label
    FROM copy_works cw
    JOIN facts f ON f.source = cw.work_id AND f.property = 'written_by'
    JOIN entities a ON a.id = f.target AND a.classId = 'author'
    UNION
    SELECT f.source, 'branch', b.label
    FROM facts f JOIN entities b ON b.id = f.target
    WHERE f.property = 'held_at' AND b.classId = 'branch'
), names AS (
    SELECT copy_id,
           group_concat(CASE WHEN role = 'title' THEN label END, ', ') AS title,
           group_concat(CASE WHEN role = 'author' THEN label END, ', ') AS author,
           group_concat(CASE WHEN role = 'edition' THEN label END, ', ') AS edition,
           group_concat(CASE WHEN role = 'branch' THEN label END, ', ') AS branch
    FROM (SELECT * FROM catalog_labels ORDER BY copy_id, role, label)
    GROUP BY copy_id
)
SELECT n.title, n.author, c.label AS copy, n.branch, i.shelf_location,
       CASE WHEN i.copy_id IS NULL THEN NULL
            WHEN l.loan_id IS NULL THEN 'Available'
            ELSE 'On loan' END AS loan_status,
       n.edition, i.acquired_on, i.acquisition_cost, i.condition, c.id AS copy_id
FROM entities c
LEFT JOIN names n ON n.copy_id = c.id
LEFT JOIN inventory i ON i.copy_id = c.id
LEFT JOIN loans l ON l.copy_id = c.id AND l.returned_on IS NULL
WHERE c.classId = 'copy'
"""


def add_library_data(db):
    """Apply the version 2 migration inside init_db's existing transaction."""
    db.execute("""
        CREATE TABLE inventory (
            copy_id TEXT PRIMARY KEY NOT NULL REFERENCES entities(id),
            shelf_location TEXT NOT NULL,
            acquired_on TEXT NOT NULL,
            acquisition_cost NUMERIC NOT NULL CHECK(acquisition_cost >= 0),
            condition TEXT NOT NULL
        )
    """)
    db.execute("""
        CREATE TABLE members (
            member_id TEXT PRIMARY KEY NOT NULL,
            display_name TEXT NOT NULL,
            joined_on TEXT NOT NULL
        )
    """)
    db.execute("""
        CREATE TABLE loans (
            loan_id TEXT PRIMARY KEY NOT NULL,
            copy_id TEXT NOT NULL REFERENCES inventory(copy_id),
            member_id TEXT NOT NULL REFERENCES members(member_id),
            checked_out_on TEXT NOT NULL,
            due_on TEXT NOT NULL CHECK(due_on >= checked_out_on),
            returned_on TEXT CHECK(returned_on >= checked_out_on)
        )
    """)
    db.execute("CREATE UNIQUE INDEX one_open_loan_per_copy ON loans(copy_id) WHERE returned_on IS NULL")
    db.execute(CATALOG_VIEW)

    # Seed operational values only for original holdings still classified as copies.
    # Existing users may have added, renamed, removed, or reclassified records.
    holdings = [
        ("copy_1001", "Fiction / A-12", "2023-08-14", 14.95, "Good"),
        ("copy_1002", "Youth / B-04", "2024-01-19", 15.50, "Good"),
        ("copy_1003", "Fiction / A-12", "2022-11-05", 26.75, "Worn jacket"),
        ("copy_1004", "Fiction / C-07", "2023-03-09", 16.25, "Good"),
        ("copy_1005", "Fiction / A-14", "2024-06-17", 16.95, "Like new"),
        ("copy_1006", "Fiction / B-02", "2023-09-23", 17.25, "Good"),
        ("copy_1007", "Fiction / C-03", "2023-05-12", 24.99, "Rebound"),
        ("copy_1008", "Fiction / A-19", "2022-10-06", 22.50, "Good"),
        ("copy_1009", "Youth / C-11", "2024-02-20", 23.75, "Like new"),
    ]
    copy_ids = {row[0] for row in db.execute("SELECT id FROM entities WHERE classId = 'copy'")}
    inventory = [row for row in holdings if row[0] in copy_ids]
    db.executemany("INSERT INTO inventory VALUES (?, ?, ?, ?, ?)", inventory)

    db.executemany("INSERT INTO members VALUES (?, ?, ?)", [
        ("M-101", "Mira Chen", "2024-01-12"),
        ("M-102", "Elliot Brooks", "2024-03-04"),
        ("M-103", "Nia Rivera", "2024-05-27"),
        ("M-104", "Theo Park", "2024-06-15"),
    ])
    loans = [
        ("L-201", "copy_1001", "M-103", "2026-09-06", "2026-09-27", "2026-09-25"),
        ("L-202", "copy_1003", "M-101", "2026-10-05", "2026-10-26", "2026-10-20"),
        ("L-203", "copy_1006", "M-104", "2026-10-16", "2026-11-06", "2026-11-02"),
        ("L-204", "copy_1008", "M-102", "2026-11-01", "2026-11-22", "2026-11-20"),
        ("L-205", "copy_1001", "M-102", "2026-11-25", "2026-12-16", None),
        ("L-206", "copy_1007", "M-101", "2026-11-29", "2026-12-20", None),
    ]
    inventory_ids = {row[0] for row in inventory}
    db.executemany("INSERT INTO loans VALUES (?, ?, ?, ?, ?, ?)",
                   [row for row in loans if row[1] in inventory_ids])
