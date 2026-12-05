import io
import json
import tempfile
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import engine
import planner
import server


class QueryTraceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db = Path(temp.name) / "library.sqlite3"
        engine.init_db(db)
        self.enterContext(patch.object(server, "DATABASE", db))
        http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.addCleanup(http.server_close)
        worker = Thread(target=http.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(http.shutdown)
        self.url = f"http://127.0.0.1:{http.server_port}/api/query"

    def query(self, payload, stream=True):
        headers = {"Content-Type": "application/json",
                   "Accept": "application/x-ndjson" if stream else "application/json"}
        return urlopen(Request(self.url, data=json.dumps(payload).encode(), headers=headers), timeout=10)

    def test_stream_delivers_request_while_model_reply_is_pending(self):
        release = Event()
        content = '{\n  "choice": "work"\n}'
        raw = json.dumps({"message": {"content": content}}, indent=2) + "\n"

        def model_reply(request, timeout):
            if not release.wait(5):
                raise RuntimeError("The browser did not receive the request event in time.")
            response = io.BytesIO(raw.encode())
            response.status = 200
            return response

        payload = {"question": "Which works did Ursula K. Le Guin write?"}
        with patch.object(planner, "urlopen", side_effect=model_reply) as model, self.query(payload) as response:
            self.assertEqual(response.headers.get_content_type(), "application/x-ndjson")
            events = []
            try:
                for line in response:
                    record = json.loads(line)
                    self.assertEqual(record["type"], "event")
                    events.append(record["event"])
                    if record["event"]["title"] == "Ollama request":
                        break
            finally:
                release.set()
            remaining = [json.loads(line) for line in response]
        self.assertEqual(remaining[-1]["type"], "result")
        events.extend(record["event"] for record in remaining[:-1])
        self.assertEqual([e["seq"] for e in events], list(range(1, len(events) + 1)))
        times = [e["elapsedMs"] for e in events]
        self.assertEqual(times, sorted(times))
        titles = [e["title"] for e in events]
        milestones = ["Query received", "Ollama request", "Ollama response", "Assistant output",
                      "Parsed model choice", "Selected plan", "Compiled SQL", "Query results", "Query complete"]
        self.assertEqual([t for t in titles if t in milestones], milestones)
        values = {e["title"]: e["data"] for e in events}
        summary = remaining[-1]["result"]
        self.assertEqual(values["Ollama request"]["body"], model.call_args.args[0].data.decode())
        self.assertEqual(values["Ollama response"]["body"], raw)
        self.assertEqual(values["Assistant output"], content)
        self.assertEqual(values["Selected plan"], summary["plan"])
        self.assertEqual(values["Compiled SQL"], {"sql": summary["sql"], "params": summary["params"]})
        self.assertEqual(values["Query results"], {"rows": summary["rows"], "rowCount": 2})
        self.assertEqual([row["id"] for row in summary["rows"]], ["earthsea", "left_hand"])

    def test_examples_builder_and_errors_keep_their_own_transcript(self):
        for payload, source in [({"example": "copies"}, "Loaded saved example"),
                                ({"plan": {"start": "work", "count": True}}, "Using path from the builder")]:
            with self.subTest(payload=payload), self.query(payload) as streamed, self.query(payload, False) as plain:
                records = [json.loads(line) for line in streamed]
                self.assertEqual(records[-1], {"type": "result", "result": json.load(plain)})
                events = [r["event"] for r in records[:-1]]
                self.assertEqual(events[0]["seq"], 1)
                self.assertEqual(events[0]["data"], payload)
                self.assertFalse(next(e["data"]["callsOllama"] for e in events if e["title"] == source))
                self.assertFalse(any(e["stage"] == "ollama" for e in events))
        invalid = {"plan": {"start": "unknown"}}
        with self.query(invalid) as streamed:
            records = [json.loads(line) for line in streamed]
        self.assertEqual(records[-1]["type"], "error")
        self.assertEqual(records[-1]["origin"], "builder")
        self.assertEqual(records[-2]["event"]["title"], "Query stopped")
        titles = [r["event"]["title"] for r in records[:-1]]
        self.assertIn("Using path from the builder", titles)
        self.assertNotIn("Query results", titles)
        with self.assertRaises(HTTPError) as caught:
            self.query(invalid, False)
        with caught.exception as response:
            self.assertEqual(response.status, 422)
            self.assertEqual(json.load(response)["error"], records[-1]["error"])
