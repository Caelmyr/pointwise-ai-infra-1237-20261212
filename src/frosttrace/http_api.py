"""Small standard-library HTTP adapter for the frost workbench."""

from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from .app import FrosttraceApp


ROUTES = (
    ("GET", "/healthz"),
    ("GET", "/routes"),
    ("POST", "/api/diagnose"),
    ("POST", "/api/tasks"),
    ("GET", "/api/tasks"),
    ("GET", "/api/tasks/{task_id}"),
    ("POST", "/api/tasks/{task_id}/preview"),
    ("POST", "/api/tasks/{task_id}/claim"),
    ("POST", "/api/tasks/{task_id}/after-check"),
    ("GET", "/api/tasks/{task_id}/release"),
    ("POST", "/api/tasks/{task_id}/release"),
)


class FrosttraceHandler(BaseHTTPRequestHandler):
    app: FrosttraceApp

    def log_message(self, format: str, *args: object) -> None:
        return

    def _send(self, status: int, payload: object) -> None:
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("request body must be an object")
        return payload

    def _parts(self) -> list[str]:
        return [part for part in urlparse(self.path).path.split("/") if part]

    def do_GET(self) -> None:
        try:
            parts = self._parts()
            if parts == ["healthz"]:
                self._send(HTTPStatus.OK, self.app.health())
                return
            if parts == ["routes"]:
                self._send(HTTPStatus.OK, {"routes": [{"method": m, "path": p} for m, p in ROUTES]})
                return
            if parts == ["api", "tasks"]:
                self._send(HTTPStatus.OK, {"tasks": self.app.tasks()})
                return
            if len(parts) == 3 and parts[:2] == ["api", "tasks"]:
                self._send(HTTPStatus.OK, self.app.task(parts[2]))
                return
            if len(parts) == 4 and parts[:2] == ["api", "tasks"] and parts[3] == "release":
                self._send(HTTPStatus.OK, self.app.release_state(parts[2]))
                return
            self._send(HTTPStatus.NOT_FOUND, {"error": "not_found"})
        except KeyError as exc:
            self._send(HTTPStatus.NOT_FOUND, {"error": "not_found", "detail": str(exc)})
        except (ValueError, RuntimeError) as exc:
            self._send(HTTPStatus.CONFLICT, {"error": type(exc).__name__, "detail": str(exc)})

    def do_POST(self) -> None:
        try:
            parts = self._parts()
            body = self._body()
            if parts == ["api", "diagnose"]:
                result = self.app.diagnose(body["payload"], version=int(body.get("version", 1)))
                self._send(HTTPStatus.CREATED, result)
                return
            if parts == ["api", "tasks"]:
                task = self.app.issue_task(
                    report_version=int(body["report_version"]),
                    policy=body.get("policy"),
                    capacity=int(body.get("capacity", 2)),
                )
                self._send(HTTPStatus.CREATED, task)
                return
            if len(parts) == 4 and parts[:2] == ["api", "tasks"] and parts[3] == "preview":
                preview = self.app.preview_policy(
                    report_version=int(body["report_version"]),
                    policy=str(body["policy"]),
                    capacity=int(body.get("capacity", 2)),
                )
                self._send(HTTPStatus.OK, preview)
                return
            if len(parts) == 4 and parts[:2] == ["api", "tasks"] and parts[3] == "claim":
                receipt = self.app.claim(parts[2], str(body["claim_id"]))
                self._send(HTTPStatus.OK, receipt)
                return
            if len(parts) == 4 and parts[:2] == ["api", "tasks"] and parts[3] == "after-check":
                result = self.app.after_check(
                    parts[2],
                    evaporator_id=str(body["evaporator_id"]),
                    observed_mm=body["observed_mm"],
                    reference_mm=body.get("reference_mm"),
                    evidence_id=str(body["evidence_id"]),
                )
                self._send(HTTPStatus.CREATED, result)
                return
            if len(parts) == 4 and parts[:2] == ["api", "tasks"] and parts[3] == "release":
                result = self.app.release(parts[2])
                self._send(HTTPStatus.CREATED, result)
                return
            self._send(HTTPStatus.NOT_FOUND, {"error": "not_found"})
        except KeyError as exc:
            self._send(HTTPStatus.NOT_FOUND, {"error": "not_found", "detail": str(exc)})
        except (ValueError, RuntimeError) as exc:
            self._send(HTTPStatus.CONFLICT, {"error": type(exc).__name__, "detail": str(exc)})


def make_server(app: FrosttraceApp, host: str = "127.0.0.1", port: int = 24632) -> ThreadingHTTPServer:
    handler = type("BoundFrosttraceHandler", (FrosttraceHandler,), {"app": app})
    return ThreadingHTTPServer((host, port), handler)


def serve(app: FrosttraceApp, host: str, port: int) -> None:
    server = make_server(app, host, port)
    try:
        server.serve_forever()
    finally:
        server.server_close()

