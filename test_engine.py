import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import engine


class EngineTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "library.db"
        engine.init_db(self.path)

    def test_query_and_trace_replay(self):
        plan = {
            "start": "work", "filters": [{"at": 0, "value": "A Wizard of Earthsea"}],
            "steps": [{"property": "edition_of", "reverse": True},
                      {"property": "copy_of", "reverse": True}, {"property": "held_at"}],
        }
        result = engine.execute_plan(self.path, plan)
        self.assertEqual(result["path"], ["work", "edition", "copy", "branch"])
        self.assertEqual([row["id"] for row in result["rows"]], ["central", "riverside"])
        self.assertNotIn("Earthsea", result["sql"])
        with closing(sqlite3.connect(self.path)) as db:
            replay = db.execute(result["sql"], result["params"]).fetchall()
        self.assertEqual(replay, [("central", "Central Library"), ("riverside", "Riverside Branch")])
        self.assertEqual(engine.execute_plan(self.path, dict(plan, count=True, select=2))["rows"], [{"count": 3}])

    def test_trace_explains_traversal_filters_and_results(self):
        plan = {
            "start": "work", "steps": [{"property": "written_by"}, {"property": "written_by", "reverse": True}],
            "filters": [{"at": 0, "value": "earthsea"}, {"at": 1, "value": "Ursula K. Le Guin"}],
            "select": 2, "count": True,
        }
        events = []
        result = engine.execute_plan(self.path, plan, lambda stage, title, data: events.append((title, data)))
        steps = [data for title, data in events if title == "Validated relationship step"]
        self.assertEqual([(s["fromClass"], s["direction"], s["toClass"]) for s in steps],
                         [("work", "forward", "author"), ("author", "reverse", "work")])
        filters = [data for title, data in events if title == "Resolved record filter"]
        self.assertEqual([(f["position"], f["class"], f["field"]) for f in filters],
                         [(0, "work", "id"), (1, "author", "label")])
        self.assertEqual(dict(events)["Selected output"]["projection"], "COUNT(DISTINCT n2.id) AS count")
        statements = [data for title, data in events if title == "SQLite statement"]
        self.assertEqual((statements[0], statements[-1]), ("BEGIN", "COMMIT"))
        executed = next(s for s in statements if s.startswith("SELECT COUNT"))
        self.assertIn("n0.id = 'earthsea'", executed)
        self.assertIn("n1.label = 'Ursula K. Le Guin'", executed)
        sql_index = events.index(("Compiled SQL", {"sql": result["sql"], "params": result["params"]}))
        executed_index = events.index(("SQLite statement", executed))
        result_index = events.index(("Query results", {"rowCount": 1, "rows": [{"count": 2}]}))
        self.assertLess(sql_index, executed_index)
        self.assertLess(executed_index, result_index)

    def test_failed_plan_keeps_the_last_attempted_lookup(self):
        events = []
        plan = {"start": "work", "steps": [{"property": "written_by"}, {"property": "missing"}]}
        with self.assertRaisesRegex(ValueError, "Unknown properties ID"):
            engine.execute_plan(self.path, plan, lambda stage, title, data: events.append((title, data)))
        self.assertIn("Validated relationship step", [title for title, _ in events])
        self.assertIn(("SQLite statement", "SELECT * FROM properties WHERE id = 'missing'"), events)
        self.assertEqual(events[-1], ("SQLite statement", "ROLLBACK"))
        self.assertNotIn("Compiled SQL", [title for title, _ in events])
        self.assertNotIn("Query results", [title for title, _ in events])

    def test_graph_traces_snapshot_counts_and_propagates_subscriber_errors(self):
        events = []
        graph = engine.get_graph(self.path, lambda stage, title, data: events.append((title, data)))
        self.assertIn(("Loaded ontology snapshot", {k: len(v) for k, v in graph.items()}), events)
        for kind in graph:
            self.assertIn(("SQLite statement", f"SELECT * FROM {kind} ORDER BY rowid"), events)

        def disconnected(stage, title, data):
            if title == "SQLite statement":
                raise BrokenPipeError()

        with self.assertRaises(BrokenPipeError):
            engine.get_graph(self.path, disconnected)

    def test_new_definition_changes_live_queries_and_survives_initialization(self):
        new_class = engine.create_item(self.path, "classes", {"label": "Événement"})
        entity = engine.create_item(self.path, "entities", {"label": "Atelier du café", "classId": new_class["id"]})
        relation = engine.create_item(self.path, "properties", {
            "label": "hosted at", "source": new_class["id"], "target": "branch",
        })
        engine.create_item(self.path, "facts", {"source": entity["id"], "property": relation["id"], "target": "central"})
        engine.init_db(self.path)
        result = engine.execute_plan(self.path, {
            "start": new_class["id"], "steps": [{"property": relation["id"]}],
            "filters": [{"at": 0, "value": "Atelier du cafe\u0301"}],
        })
        self.assertEqual(result["rows"], [{"id": "central", "label": "Central Library"}])
        engine.update_item(self.path, "classes", new_class["id"], {"label": "Event"})
        self.assertIn("Event", [record["label"] for record in engine.get_graph(self.path)["classes"]])

    def test_incompatible_edits_leave_graph_intact(self):
        original = engine.get_graph(self.path)
        operations = [
            ("facts", None, {"source": "earthsea", "property": "held_at", "target": "central"}),
            ("facts", None, {"source": "earthsea", "property": "written_by", "target": "central"}),
            ("properties", "held_at", {"target": "author"}),
            ("entities", "earthsea", {"classId": "copy"}),
            ("entities", "earthsea", {"id": "another_id"}),
        ]
        for kind, item_id, data in operations:
            with self.subTest(kind=kind, item_id=item_id), self.assertRaises(ValueError):
                if item_id:
                    engine.update_item(self.path, kind, item_id, data)
                else:
                    engine.create_item(self.path, kind, data)
        self.assertEqual(engine.get_graph(self.path), original)

    def test_concurrent_duplicate_facts_and_retry(self):
        fact = {"source": "hobbit", "property": "has_genre", "target": "science_fiction"}
        def submit(_):
            try:
                return engine.create_item(self.path, "facts", fact)
            except ValueError:
                return None
        with ThreadPoolExecutor(max_workers=4) as pool:
            created = [item for item in pool.map(submit, range(4)) if item]
        self.assertEqual(len(created), 1)
        updated = engine.update_item(self.path, "facts", created[0]["id"], {"source": "earthsea"})
        self.assertEqual(updated["source"], "earthsea")

    def test_invalid_plans_cannot_change_data(self):
        invalid = [
            {"start": "branch", "steps": [{"property": "written_by"}]},
            {"start": "author", "select": False},
            {"start": "author", "count": "false"},
            {"start": "work", "steps": [{"property": "written_by", "reverse": 1}]},
            {"start": "branch", "filters": [{"at": 7, "value": "central"}]},
            {"start": "unknown"},
            {"start": "work", "sql": "DELETE FROM entities"},
            {"start": "work", "steps": [{"property": "written_by"}] * 7},
        ]
        for plan in invalid:
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                engine.execute_plan(self.path, plan)
        query = {"start": "branch", "filters": [{"at": 0, "value": "anything' OR 1=1 --"}]}
        self.assertEqual(engine.execute_plan(self.path, query)["rows"], [])

    def test_id_filter_remains_unambiguous_after_new_records(self):
        engine.create_item(self.path, "entities", {"label": "earthsea", "classId": "work"})
        result = engine.execute_plan(self.path, {"start": "work", "filters": [{"at": 0, "value": "earthsea"}]})
        self.assertEqual(result["rows"], [{"id": "earthsea", "label": "A Wizard of Earthsea"}])

    def test_draft_is_atomic_and_checks_live_definitions(self):
        draft = {
            "classLabel": "Exhibition", "classDescription": "A temporary display.",
            "relationshipLabel": "hosts exhibition", "relationshipDescription": "Connects a branch to a display.",
            "existingClass": "branch", "direction": "to_new",
        }
        before = engine.get_graph(self.path)
        for changes in ({"relationshipLabel": " "}, {"existingClass": "missing"}, {"direction": "sideways"},
                        {"classDescription": ""}, {"ignored": True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                engine.apply_draft(self.path, dict(draft, **changes))
            self.assertEqual(engine.get_graph(self.path), before)
        ids = engine.apply_draft(self.path, draft)
        after = engine.get_graph(self.path)
        prop = next(p for p in after["properties"] if p["id"] == ids["propertyId"])
        self.assertEqual((prop["source"], prop["target"]), ("branch", ids["classId"]))
        with self.assertRaises(ValueError):
            engine.apply_draft(self.path, dict(draft, classLabel="exhibition"))
        self.assertEqual(engine.get_graph(self.path), after)
        reverse = engine.apply_draft(self.path, dict(draft, classLabel="Workshop", direction="from_new"))
        prop = next(p for p in engine.get_graph(self.path)["properties"] if p["id"] == reverse["propertyId"])
        self.assertEqual((prop["source"], prop["target"]), (reverse["classId"], "branch"))


if __name__ == "__main__":
    unittest.main()
