import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import planner


class LocalPlanningTests(unittest.TestCase):
    graph = {
        "classes": [{"id": key, "label": key.title(), "description": ""}
                    for key in ("branch", "copy", "event")],
        "properties": [
            {"id": "held_at", "label": "held at", "source": "copy", "target": "branch", "description": ""},
            {"id": "hosted_at", "label": "hosted at", "source": "event", "target": "branch", "description": ""},
        ],
        "entities": [{"id": "central", "label": "Central Library", "classId": "branch"}],
        "facts": [],
    }

    def interpret(self, question, expected_type):
        response = {"message": {"content": json.dumps({"choice": expected_type})}}
        with patch.object(planner, "_request", return_value=response) as request:
            plan = planner.plan_question(question, self.graph)
        payload = request.call_args.args[1]
        choices = payload["format"]["properties"]["choice"]["enum"]
        self.assertEqual(set(choices), {expected_type, "unsupported"})
        return plan

    def test_explicit_custom_class_constrains_return_type(self):
        plan = self.interpret("What events does Central Library host?", "event")
        self.assertEqual(plan["steps"], [{"property": "hosted_at", "reverse": True}])
        self.assertEqual(plan["filters"], [{"at": 0, "value": "central"}])
        self.assertFalse(plan["count"])

    def test_count_preserved_for_explicit_quantity_question(self):
        plan = self.interpret("How many physical copies are at Central Library?", "copy")
        self.assertTrue(plan["count"])
        self.assertEqual(plan["steps"], [{"property": "held_at", "reverse": True}])

    def test_unknown_name_never_becomes_global_listing(self):
        events = []
        with patch.object(planner, "urlopen") as network, self.assertRaisesRegex(ValueError, "exact name"):
            planner.plan_question("Which events are at Somewhere Else?", self.graph,
                                  trace=lambda *event: events.append(event))
        self.assertIn(("planner", "Matched records", []), events)
        network.assert_not_called()

    def test_trace_shows_wire_text_and_links_model_choice_to_count_plan(self):
        content = '{\n  "choice": "copy" \n}'
        raw_body = json.dumps({"message": {"content": content}, "note": "Café"},
                              indent=2, ensure_ascii=False) + "\n"
        response = io.BytesIO(raw_body.encode("utf-8"))
        response.status = 200
        events = []
        with patch.object(planner, "urlopen", return_value=response) as network:
            plan = planner.plan_question("How many copies are at Central Library?", self.graph,
                                         trace=lambda *event: events.append(event))
        outgoing = network.call_args.args[0]
        by_title = {title: data for _, title, data in events}
        self.assertEqual(by_title["Ollama request"], {
            "method": "POST", "path": "/api/chat", "body": outgoing.data.decode("utf-8"),
        })
        system, user = json.loads(outgoing.data)["messages"]
        self.assertEqual(by_title["System prompt"], system["content"])
        self.assertEqual(by_title["User prompt"], user["content"])
        self.assertEqual(by_title["Ollama response"], {"status": 200, "body": raw_body})
        self.assertEqual(by_title["Assistant output"], content)
        self.assertEqual(by_title["Matched records"], self.graph["entities"])
        self.assertEqual(by_title["Grounded request"], {"targetClass": "copy", "count": True})
        self.assertEqual(by_title["Parsed model choice"], {"choice": "copy"})
        self.assertEqual(by_title["Selected plan"], plan)
        self.assertEqual(plan, {**by_title["Candidate plans"]["copy"]["plan"], "count": True})
        self.assertIsNone(by_title["Candidate plans"]["unsupported"]["plan"])
        self.assertEqual([title for _, title, _ in events][-5:], [
            "Ollama request", "Ollama response", "Assistant output", "Parsed model choice", "Selected plan",
        ])

    def test_trace_preserves_unreadable_responses_and_http_errors(self):
        raw_body = "service busy\nretry later\n"
        for status, message in [(200, "unreadable response"), (503, "HTTP 503")]:
            with self.subTest(status=status):
                events = []
                stream = io.BytesIO(raw_body.encode())
                stream.status = status
                error = HTTPError("http://ollama/api/chat", status, "Busy", {}, stream) if status != 200 else None
                with patch.object(planner, "urlopen", return_value=stream, side_effect=error):
                    with self.assertRaisesRegex(RuntimeError, message):
                        planner.plan_question("Which events are at Central Library?", self.graph,
                                              trace=lambda *event: events.append(event))
                self.assertEqual(events[-1], ("ollama", "Ollama response", {"status": status, "body": raw_body}))

    def test_trace_preserves_assistant_output_before_rejecting_choice(self):
        for content, error, last_event in [
            ("invalid JSON", RuntimeError, ("ollama", "Assistant output", "invalid JSON")),
            ('{"choice": "unsupported"}', ValueError, ("planner", "Parsed model choice", {"choice": "unsupported"})),
        ]:
            with self.subTest(content=content):
                events = []
                with patch.object(planner, "_request", return_value={"message": {"content": content}}):
                    with self.assertRaises(error):
                        planner.plan_question("Which events are at Central Library?", self.graph,
                                              trace=lambda *event: events.append(event))
                self.assertEqual(events[-1], last_event)

    def test_transport_failure_keeps_outgoing_request_without_inventing_a_response(self):
        events = []
        with patch.object(planner, "urlopen", side_effect=URLError("connection refused")):
            with self.assertRaisesRegex(RuntimeError, "could not be reached"):
                planner.plan_question("Which events are at Central Library?", self.graph,
                                      trace=lambda *event: events.append(event))
        self.assertEqual([title for _, title, _ in events][-2:], ["Ollama request", "Ollama connection failed"])
        self.assertIn("connection refused", events[-1][2])


if __name__ == "__main__":
    unittest.main()
