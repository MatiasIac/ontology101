import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import engine


class LibraryDataTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "library.sqlite"

    def version_one(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(engine.SCHEMA)
            engine._seed(db)
            db.execute("PRAGMA user_version = 1")

    def test_version_one_upgrade_preserves_graph_and_seeds_once(self):
        self.version_one()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE entities SET label = 'My copy' WHERE id = 'copy_1001'")
            db.execute("DELETE FROM facts WHERE source = 'copy_1003'")
            db.execute("UPDATE entities SET classId = 'edition' WHERE id = 'copy_1003'")
            db.execute("INSERT INTO entities VALUES ('new_copy', 'Donation', 'copy')")
        previous = engine.get_graph(self.path)
        engine.init_db(self.path)
        self.assertEqual(engine.get_graph(self.path), previous)
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM inventory").fetchone(), (8,))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM loans WHERE copy_id = 'copy_1003'").fetchone(), (0,))
            self.assertEqual(db.execute(
                "SELECT copy, acquisition_cost, loan_status FROM library_catalog WHERE copy_id='new_copy'"
            ).fetchone(), ("Donation", None, None))
            db.execute("UPDATE inventory SET acquisition_cost = 12.34 WHERE copy_id = 'copy_1001'")
            db.execute("DELETE FROM loans WHERE loan_id = 'L-205'")
        engine.init_db(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (2,))
            self.assertEqual(db.execute(
                "SELECT copy, acquisition_cost, loan_status FROM library_catalog WHERE copy_id = 'copy_1001'"
            ).fetchone(), ("My copy", 12.34, "Available"))

    def test_catalog_reflects_graph_edits_and_keeps_one_row_per_copy(self):
        engine.init_db(self.path)
        engine.update_item(self.path, "entities", "earthsea", {"label": "Earthsea (renamed)"})
        engine.create_item(self.path, "facts", {"source": "earthsea", "property": "written_by", "target": "butler"})
        engine.create_item(self.path, "facts", {"source": "copy_1001", "property": "held_at", "target": "hilltop"})
        engine.create_item(self.path, "facts", {
            "source": "copy_1001", "property": "copy_of", "target": "earthsea_hardcover",
        })
        with closing(sqlite3.connect(self.path)) as db:
            copy = db.execute("""
                SELECT title, author, branch, acquisition_cost, loan_status
                FROM library_catalog WHERE copy_id = 'copy_1001'
            """).fetchall()
            self.assertEqual(copy, [("Earthsea (renamed)", "Octavia E. Butler, Ursula K. Le Guin",
                                     "Central Library, Hilltop Branch", 14.95, "On loan")])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM library_catalog").fetchone(), (9,))
            self.assertEqual(db.execute("SELECT display_name FROM members WHERE member_id = 'M-102'").fetchone(),
                             ("Elliot Brooks",))

    def test_migration_rolls_back_if_an_external_object_uses_a_reserved_name(self):
        self.version_one()
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("CREATE TABLE loans (message TEXT)")
        with self.assertRaises(sqlite3.OperationalError):
            engine.init_db(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (1,))
            self.assertEqual(db.execute("SELECT name FROM sqlite_schema WHERE name IN ('inventory','members')").fetchall(), [])
            self.assertEqual(db.execute("SELECT name FROM pragma_table_info('loans')").fetchall(), [("message",)])
