"""Forma's local HTTP interface for the library graph and query lab."""

import json
import logging
import os
import sqlite3
import time
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import database
import engine
import planner


DATABASE = os.environ.get("FORMA_DB", "/data/library.sqlite3")
WEB_ROOT = Path(__file__).parent / "web"
KINDS = {"classes", "properties", "entities", "facts"}


def resolve_plan(data, trace):
    if len(data) != 1 or not data.keys() <= {"example", "question", "plan"}:
        raise ValueError("Choose one question, saved example, or graph path.")
    if "plan" in data:
        if trace:
            trace("query", "Using path from the builder", {"callsOllama": False, "plan": data["plan"]})
        return "Explore a graph path", "builder", data["plan"]
    if "example" in data:
        examples = planner.examples(engine.get_graph(DATABASE, trace=trace))
        example = next((item for item in examples if item["id"] == data["example"]), None)
        if example is None:
            raise ValueError("Unknown example.")
        if trace:
            trace("query", "Loaded saved example", {"callsOllama": False, **example})
        return example["question"], "example", example["plan"]
    question = data.get("question")
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= 500:
        raise ValueError("Enter a question between 1 and 500 characters.")
    question = question.strip()
    graph = engine.get_graph(DATABASE, trace=trace)
    return question, "ollama", planner.plan_question(question, graph, trace=trace)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_ROOT), **kwargs)

    def reply(self, data, status=HTTPStatus.OK):
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        url = urlsplit(self.path)
        route = url.path
        if not route.startswith("/api/"):
            return super().do_GET()
        if route == "/api/health":
            return self.reply({"ok": True})
        if route == "/api/status":
            return self.reply(planner.model_status())
        if route == "/api/graph":
            return self.reply(engine.get_graph(DATABASE))
        if route == "/api/examples":
            return self.reply({"examples": planner.examples(engine.get_graph(DATABASE))})
        if route == "/api/database" or route.startswith("/api/database/"):
            return self.browse_database(url)
        self.reply({"error": "Unknown API route."}, HTTPStatus.NOT_FOUND)

    def browse_database(self, url):
        table = None if url.path == "/api/database" else unquote(url.path.removeprefix("/api/database/"))
        try:
            query = parse_qs(url.query, strict_parsing=True, keep_blank_values=True, max_num_fields=2)
            if query and (table is None or query.keys() - {"offset", "limit"}):
                raise ValueError("Only table pages accept offset and limit.")
            if any(len(values) != 1 or not values[0].isascii() or not values[0].isdecimal()
                   for values in query.values()):
                raise ValueError("Supply each pagination value once as a nonnegative integer.")
            pagination = {key: int(values[0]) for key, values in query.items()}
            self.reply(database.browse(DATABASE, table, **pagination))
        except ValueError as exc:
            self.reply({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except KeyError:
            self.reply({"error": "Unknown table."}, HTTPStatus.NOT_FOUND)
        except sqlite3.Error:
            logging.exception("Could not read the SQLite database")
            self.reply({"error": "The database could not be read. Please try again."}, HTTPStatus.SERVICE_UNAVAILABLE)

    def do_POST(self):
        self.handle_change()

    def do_PUT(self):
        self.handle_change()

    def handle_change(self):
        route = urlsplit(self.path).path.strip("/").split("/")
        if not route or route[0] != "api":
            return self.reply({"error": "Unknown API route."}, HTTPStatus.NOT_FOUND)
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc != self.headers.get("Host"):
            return self.reply({"error": "Open Forma directly to make changes."}, HTTPStatus.FORBIDDEN)
        if self.headers.get_content_type() != "application/json":
            return self.reply({"error": "Expected a JSON request."}, HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 16384:
                raise ValueError("Please send between 1 and 16384 bytes.")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object.")
            if route == ["api", "query"] and self.command == "POST":
                return self.run_query(data)
            if self.command == "POST" and route == ["api", "draft"]:
                draft = planner.draft_definition(data.get("description"), engine.get_graph(DATABASE))
                return self.reply({"draft": draft})
            if self.command == "POST" and route == ["api", "draft", "apply"]:
                created = engine.apply_draft(DATABASE, data.get("draft"))
                return self.reply(dict(created, graph=engine.get_graph(DATABASE)), HTTPStatus.CREATED)
            if len(route) == 2 and route[1] in KINDS and self.command == "POST":
                engine.create_item(DATABASE, route[1], data)
                return self.reply(engine.get_graph(DATABASE), HTTPStatus.CREATED)
            if len(route) == 3 and route[1] in KINDS and self.command == "PUT":
                engine.update_item(DATABASE, route[1], route[2], data)
                return self.reply(engine.get_graph(DATABASE))
            self.reply({"error": "Unknown API route."}, HTTPStatus.NOT_FOUND)
        except (ValueError, sqlite3.IntegrityError) as exc:
            self.reply({"error": str(exc)}, HTTPStatus.UNPROCESSABLE_ENTITY)
        except KeyError:
            self.reply({"error": "Unknown item or missing field."}, HTTPStatus.BAD_REQUEST)
        except RuntimeError as exc:
            self.reply({"error": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE)
        except ConnectionError:
            pass
        except Exception:
            logging.exception("Request failed")
            self.reply({"error": "The server could not complete this request."}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def stream_record(self, record):
        line = json.dumps(record, separators=(",", ":")) + "\n"
        self.wfile.write(line.encode("utf-8"))
        self.wfile.flush()

    def start_query_trace(self):
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        started = time.monotonic_ns()
        sequence = 0

        def emit(stage, title, data):
            nonlocal sequence
            sequence += 1
            event = {"seq": sequence, "elapsedMs": (time.monotonic_ns() - started) // 1_000_000,
                     "stage": stage, "title": title, "data": data}
            self.stream_record({"type": "event", "event": event})

        return emit

    def run_query(self, data):
        trace = None
        accepted = self.headers.get("Accept", "").lower().split(",")
        if any(item.strip() == "application/x-ndjson" for item in accepted):
            trace = self.start_query_trace()
            trace("query", "Query received", data)
        origin = None
        plan = None
        try:
            question, origin, plan = resolve_plan(data, trace)
            result = engine.execute_plan(DATABASE, plan, trace=trace)
        except ValueError as exc:
            error, status = str(exc), HTTPStatus.UNPROCESSABLE_ENTITY
        except RuntimeError as exc:
            error, status = str(exc), HTTPStatus.SERVICE_UNAVAILABLE
        except ConnectionError:
            raise
        except Exception:
            logging.exception("Query failed")
            error, status = "The server could not complete this query.", HTTPStatus.INTERNAL_SERVER_ERROR
        else:
            summary = dict(result, question=question, plan=plan, origin=origin)
            if trace:
                trace("query", "Query complete", {"rowsReturned": len(result["rows"])})
                return self.stream_record({"type": "result", "result": summary})
            return self.reply(summary)
        failure = {"error": error}
        if origin is not None:
            failure.update(plan=plan, origin=origin)
        if trace:
            trace("query", "Query stopped", error)
            return self.stream_record({"type": "error", **failure})
        self.reply(failure, status)


if __name__ == "__main__":
    engine.init_db(DATABASE)
    print("Forma is listening on port 8080", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
