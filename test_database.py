import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen

import engine
import server


class DatabaseBrowserTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "local library.sqlite3"
        engine.init_db(self.db)
        self.enterContext(patch.object(server, "DATABASE", self.db))
        http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.addCleanup(http.server_close)
        worker = Thread(target=http.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(http.shutdown)
        self.url = f"http://127.0.0.1:{http.server_port}/api/database"

    def read(self, suffix=""):
        with urlopen(self.url + suffix, timeout=3) as response:
            return json.load(response)

    def test_live_rows_and_metadata(self):
        catalog = {table["name"]: table for table in self.read()["tables"]}
        self.assertEqual(set(catalog), {"classes", "entities", "facts", "inventory", "library_catalog",
                                        "loans", "members", "properties"})
        self.assertEqual(catalog["library_catalog"]["kind"], "view")
        self.assertEqual(catalog["loans"]["kind"], "table")
        entities = catalog["entities"]
        self.assertEqual(entities["columns"][0], {"name": "id", "type": "TEXT", "primaryKey": True})
        entity = engine.create_item(self.db, "entities", {"id": "aaa", "label": "A new title", "classId": "work"})
        page = self.read("/entities?limit=2&offset=0")
        self.assertEqual(page["rowCount"], entities["rowCount"] + 1)
        self.assertEqual(page["rows"][0], entity)
        self.assertEqual(page["linkedLabels"][0], {"classId": "Work"})
        self.assertEqual(page["rows"][1:], self.read("/entities?limit=1&offset=1")["rows"])
        self.assertEqual(self.read("/entities?offset=999")["rows"], [])

    def test_sample_loans_expose_both_stored_values_and_linked_labels(self):
        members = {row["member_id"]: row["display_name"] for row in self.read("/members")["rows"]}
        catalog = {row["copy_id"]: row for row in self.read("/library_catalog")["rows"]}
        page = self.read("/loans")
        self.assertGreater(len(page["rows"]), 0)
        self.assertEqual(len(page["rows"]), len(page["linkedLabels"]))
        for row, labels in zip(page["rows"], page["linkedLabels"]):
            copy = catalog[row["copy_id"]]
            self.assertEqual(labels, {"copy_id": f"{copy['title']} · {copy['copy']}",
                                      "member_id": members[row["member_id"]]})
            self.assertLessEqual(row["checked_out_on"], row["due_on"])

        engine.update_item(self.db, "entities", "earthsea", {"label": "A revised title"})
        inventory = self.read("/inventory")
        copy_labels = {row["copy_id"]: labels["copy_id"] for row, labels in
                       zip(inventory["rows"], inventory["linkedLabels"])}
        self.assertEqual(copy_labels["copy_1001"], "A revised title · Copy 1001")

    def test_graph_references_display_current_labels_alongside_ids(self):
        page = self.read("/facts")
        fact, labels = next((r, l) for r, l in zip(page["rows"], page["linkedLabels"])
                            if r["source"] == "earthsea" and r["property"] == "written_by")
        self.assertEqual(fact["target"], "le_guin")
        self.assertEqual(labels, {"source": "A Wizard of Earthsea", "property": "written by",
                                  "target": "Ursula K. Le Guin"})

    def test_catalog_discovers_quoted_user_tables_and_handles_empty_rows(self):
        name = 'local "archive"'
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('CREATE TABLE "local ""archive""" (item INTEGER PRIMARY KEY AUTOINCREMENT, data BLOB)')
            db.execute('CREATE VIEW titles AS SELECT label FROM entities')
        names = [t["name"] for t in self.read()["tables"]]
        self.assertIn(name, names)
        self.assertNotIn("sqlite_sequence", names)
        self.assertNotIn("titles", names)
        suffix = "/" + quote(name)
        self.assertEqual(self.read(suffix)["rows"], [])
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('INSERT INTO "local ""archive""" (data) VALUES (?)', (b"ab",))
            db.execute('INSERT INTO "local ""archive""" (data) VALUES (NULL)')
        self.assertEqual(self.read(suffix)["rows"], [{"item": 1, "data": "X'6162'"}, {"item": 2, "data": None}])

    def test_http_errors_for_missing_tables_and_invalid_pages(self):
        for suffix, status in [("/missing", 404), ("/sqlite_schema", 404), ("/classes?offset=-1", 400),
                               ("/classes?limit=201", 400), ("/classes?limit=1&limit=2", 400)]:
            with self.subTest(suffix=suffix), self.assertRaises(HTTPError) as error:
                self.read(suffix)
            self.assertEqual(error.exception.code, status)
            with error.exception as response:
                self.assertTrue(json.load(response)["error"])
