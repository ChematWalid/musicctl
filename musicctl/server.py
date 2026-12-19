"""
JSON-RPC 2.0 over HTTP for local clients (`musicctl serve`); the protocol is in SPEC.md.

Any web page can send requests to localhost and any name can be made to resolve to it, so a
request needs the random token, a Host header that is an address or `localhost`, and no Origin.
The event stream (`GET /events`) asks for the same.
"""

from __future__ import annotations

import hmac
import inspect
import ipaddress
import itertools
import json
import logging
import os
import queue
import secrets
import threading
import time
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import replace
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import __version__
from .app import App, open_app
from .cli import build_parser, dispatch
from .commands import COMMANDS
from .core.config import MusicConfig, load_config, resolve_config_path
from .core.jobs import Job, current_job
from .core.lock import LibraryBusyError, library_lock
from .core.signals import on_stop
from .errors import EXIT_PARTIAL, MusicctlError, UsageError
from .events import Event, EventHub
from .query.expr import FIELDS
from .query.stages import STAGES, RaisingParser, Stage
from .smart.warm import WarmContext
from .ui.output import Output

log = logging.getLogger("musicctl")

STATE_FILENAME = "serve.json"
MAX_REQUEST_BYTES = 1024 * 1024
IDLE_SECONDS = 60
HEARTBEAT_SECONDS = 15.0
STOP_SECONDS = 30
JOBS_KEPT = 20  # finished ones
CLIENT_HEADER = "X-Musicctl-Client"

_client: ContextVar[str] = ContextVar("musicctl_client", default="")

PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS = -32700, -32600, -32601, -32602


class ServerJob(Job):
    """A command started with `start`; what happens in it is published as events."""

    def __init__(self, ident: int, publish: Callable[[Event], None]) -> None:
        super().__init__(waits=True, on_progress=self._progress, client=_client.get())
        self.ident = ident
        self.publish = publish
        self.thread: threading.Thread | None = None
        self.progress: Event | None = None
        self.envelope: dict[str, Any] | None = None

    def _progress(self, done: int, total: int, detail: str) -> None:
        progress = {"done": done, "total": total, "message": detail}
        if progress != self.progress:
            self.progress = progress
            self.publish({"type": "progress", "job": self.ident, **progress})


class _JobLog(logging.Handler):
    """Publishes the log messages of one job, from INFO up."""

    def __init__(self, job: ServerJob) -> None:
        super().__init__(level=logging.INFO)
        self.job = job

    def emit(self, record: logging.LogRecord) -> None:
        """Publish `record` if it was logged by this job."""
        if current_job() is self.job:
            level, message = record.levelname.lower(), record.getMessage()
            self.job.publish({"type": "log", "job": self.job.ident, "level": level, "message": message})


class Service:
    """The methods clients can call."""

    def __init__(self, config: Path | None = None, dry_run: bool = False) -> None:
        self.config = resolve_config_path(config)
        self.given = self.config if config else None  # without `-c` the file may be missing
        self.dry_run = dry_run
        self.parser = build_parser(RaisingParser)
        self.methods: dict[str, Callable[..., Any]] = {
            "capabilities": self.capabilities,
            "query": self.query,
            "command": self.command,
            "start": self.start,
            "cancel": self.cancel,
            "jobs": self.list_jobs,
        }
        self.hub = EventHub(self._library_config)
        self._jobs: dict[int, ServerJob] = {}
        self._idents = itertools.count(1)
        self._jobs_lock = threading.Lock()
        self._closing = False
        self._lock = threading.Lock()
        self._app: App | None = None
        self._config_mtime: int | None = None

    def app(self) -> App:
        """The library with warm data, opened again when the config file changed."""
        with self._lock:
            mtime = self.config.stat().st_mtime_ns if self.config.is_file() else None
            # Without its file the config would fall back to the default library: keep the open one.
            if self._app is None or (mtime is not None and mtime != self._config_mtime):
                opened = open_app(load_config(self.given))
                self._app = replace(opened, warm=WarmContext(), interactive=False)
                self._config_mtime = mtime
            return self._app

    def _library_config(self) -> MusicConfig:
        """The config in use; a file that became invalid is reported by requests, not by the event stream."""
        try:
            return self.app().cfg
        except (MusicctlError, OSError, ValueError):
            if self._app is None:
                raise
            return self._app.cfg

    def capabilities(self) -> dict[str, Any]:
        """Version, methods, commands, pipeline stages and filter fields."""
        return {
            "version": __version__,
            "methods": {name: inspect.getdoc(fn) for name, fn in self.methods.items()},
            "commands": {
                name: {
                    "help": spec.help,
                    "aliases": spec.aliases,
                    "mutates": spec.mutates,
                    "refused": spec.interactive,
                }
                for name, spec in COMMANDS.items()
            },
            "stages": {
                name: {
                    "kind": stage.kind,
                    "help": stage.help,
                    "usage": _usage(name, stage),
                    "refused": stage.interactive,
                }
                for name, stage in STAGES.items()
            },
            "fields": {name: {"kind": f.kind, "help": f.help} for name, f in FIELDS.items()},
        }

    def query(self, pipeline: str, dry_run: bool = False, refresh: bool = True) -> dict[str, Any]:
        """Run a pipeline such as `list Liked | where genre:rap`; returns the `--json` envelope."""
        flags = ["--dry-run"] * dry_run + ["--no-refresh"] * (not refresh)
        return self.command(["query", *flags, "--", pipeline])

    def command(self, args: list[str]) -> dict[str, Any]:
        """Run a musicctl command line such as `["list", "Liked"]`; returns the `--json` envelope."""
        return self._run(args, Job(client=_client.get()))

    def start(self, args: list[str]) -> dict[str, Any]:
        """Run a musicctl command line in the background; progress and result come as events."""
        with self._jobs_lock:
            if self._closing:
                raise UsageError("The server is stopping.")
            job = ServerJob(next(self._idents), self.hub.publish)
            finished = [ident for ident, old in self._jobs.items() if old.envelope is not None]
            for ident in finished[:-JOBS_KEPT]:
                del self._jobs[ident]
            self._jobs[job.ident] = job
            job.thread = threading.Thread(target=self._work, args=(args, job), daemon=True)
            job.thread.start()
        return {"job": job.ident}

    def _work(self, args: list[str], job: ServerJob) -> None:
        handler = _JobLog(job)
        log.addHandler(handler)
        try:
            job.envelope = self._run(args, job)
        finally:
            log.removeHandler(handler)
        job.publish({"type": "finished", "job": job.ident, "envelope": job.envelope})

    def cancel(self, job: int) -> dict[str, Any]:
        """Stop a job at its next step and kill the programs it runs; its `finished` event follows."""
        found = self._jobs.get(job)
        if found is None:
            raise UsageError(f"There is no job {job}.")
        running = found.envelope is None
        if running:
            found.cancel()
        return {"job": job, "running": running}

    def list_jobs(self) -> list[dict[str, Any]]:
        """Running jobs and the last finished ones, with their envelope."""
        with self._jobs_lock:
            jobs = list(self._jobs.values())
        return [
            {"job": j.ident, "running": j.envelope is None, "progress": j.progress, "envelope": j.envelope}
            for j in jobs
        ]

    def close(self) -> None:
        """Cancel the running jobs, wait until they have stopped, and end the event streams."""
        with self._jobs_lock:
            self._closing = True
            running = [j for j in self._jobs.values() if j.envelope is None]
        for job in running:
            job.cancel()
        deadline = time.monotonic() + STOP_SECONDS
        for job in running:
            if job.thread is not None:
                job.thread.join(max(0.0, deadline - time.monotonic()))
        self.hub.close()

    def _run(self, args: list[str], job: Job) -> dict[str, Any]:
        with job.active():
            return self._envelope(args)

    def _envelope(self, args: list[str]) -> dict[str, Any]:
        out = Output(json_mode=True, command=args[0] if args else "")
        try:
            parsed = self.parser.parse_args(args)
            out.command = parsed.spec.name
            out.dry_run = parsed.dry_run = parsed.dry_run or self.dry_run
            if parsed.config is not None:
                raise UsageError("The config file is chosen when the server starts.")
            parsed.config = self.given  # `config` reports it
            if parsed.spec.is_interactive(parsed):
                raise UsageError(f"{parsed.spec.name} needs a terminal; it is not available here.")
            code, error = dispatch(parsed, args, out, self.app)
            return out.envelope(code, error)
        except MusicctlError as exc:
            return out.envelope(exc.exit_code, exc)
        except SystemExit:  # --help and --version, also inside a pipeline
            return out.envelope(2, UsageError("Help is not available here; call `capabilities`."))
        except Exception as exc:  # one request must not take the server down
            log.exception("Request failed")
            return out.envelope(EXIT_PARTIAL, exc)

    def answer(self, body: bytes, client: str = "") -> Any:
        """The JSON-RPC response to a request or batch of `client`; None when nothing is to be answered."""
        token = _client.set(client)
        try:
            return self._answer(body)
        finally:
            _client.reset(token)

    def _answer(self, body: bytes) -> Any:
        try:
            request = json.loads(body)
        except (ValueError, RecursionError):
            return _error(None, PARSE_ERROR, "Invalid JSON")
        if not isinstance(request, list):
            return self._answer_one(request)
        if not request:
            return _error(None, INVALID_REQUEST, "Empty batch")
        return [r for r in map(self._answer_one, request) if r is not None] or None

    def _answer_one(self, request: Any) -> dict[str, Any] | None:
        if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
            return _error(None, INVALID_REQUEST, 'Expected an object with "jsonrpc": "2.0"')
        ident, name, params = request.get("id"), request.get("method"), request.get("params", {})
        if not isinstance(name, str) or not isinstance(ident, str | int | float | None):
            return _error(None, INVALID_REQUEST, "Bad method or id")
        method = self.methods.get(name)
        if method is None:
            response = _error(ident, METHOD_NOT_FOUND, f"Unknown method (known: {', '.join(self.methods)})")
        elif problem := _bad_params(method, params):
            response = _error(ident, INVALID_PARAMS, problem)
        else:
            try:
                response = {"jsonrpc": "2.0", "id": ident, "result": method(**params)}
            except UsageError as exc:  # commands put theirs in the envelope
                response = _error(ident, INVALID_PARAMS, str(exc))
        return response if "id" in request else None


def _error(ident: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": message}}


def _bad_params(method: Callable[..., Any], params: Any) -> str:
    """Why `params` cannot be passed to `method` ("" when they can)."""
    if not isinstance(params, dict):
        return "params must be an object"
    try:
        inspect.signature(method).bind(**params)
    except TypeError as exc:
        return str(exc)
    for name, value in params.items():
        expected: type = {"args": list, "pipeline": str, "job": int}.get(name, bool)
        if type(value) is not expected:  # true is an int for isinstance
            return f"{name} must be a {expected.__name__}"
    if not all(isinstance(a, str) for a in params.get("args", [])):
        return "args must be a list of strings"
    return ""


def _usage(name: str, stage: Stage) -> str:
    if stage.configure is None:
        return f"{name} FILTER"
    parser = RaisingParser(prog=name, add_help=False)
    stage.configure(parser)
    return " ".join(parser.format_usage().removeprefix("usage: ").split())


class RpcServer(ThreadingHTTPServer):
    """HTTP server for one `Service`; every connection has its own thread."""

    daemon_threads = True

    def __init__(self, service: Service, host: str = "127.0.0.1", port: int = 0) -> None:
        super().__init__((host, port), _Handler)
        self.service = service
        self.token = secrets.token_urlsafe(32)

    @property
    def url(self) -> str:
        """Address for clients on this computer."""
        host = str(self.server_address[0])
        return f"http://{'127.0.0.1' if host == '0.0.0.0' else host}:{self.server_port}/"


def _is_address(host: str) -> bool:
    """Whether a Host header names an IP address or localhost: a rebound DNS name is neither."""
    try:
        name = urlsplit(f"//{host}").hostname or ""
        return name == "localhost" or bool(ipaddress.ip_address(name))
    except ValueError:
        return False


class _Handler(BaseHTTPRequestHandler):
    server: RpcServer
    protocol_version = "HTTP/1.1"  # clients may keep the connection open
    disable_nagle_algorithm = True
    timeout = IDLE_SECONDS

    def _refusal(self) -> tuple[HTTPStatus, str] | None:
        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if "Origin" in self.headers or not _is_address(self.headers.get("Host", "")):
            return HTTPStatus.FORBIDDEN, "Requests from web pages are refused"
        if not hmac.compare_digest(token.encode(), self.server.token.encode()):
            return HTTPStatus.UNAUTHORIZED, "Send the token: Authorization: Bearer TOKEN"
        return None

    def _body_refusal(self) -> tuple[HTTPStatus, str] | None:
        if self.headers.get_content_type() != "application/json":
            return HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Send application/json"
        length = self.headers.get("Content-Length", "")
        if not (length.isascii() and length.isdigit()) or "Transfer-Encoding" in self.headers:
            return HTTPStatus.LENGTH_REQUIRED, "Send a Content-Length"
        if len(length) > 10 or int(length) > MAX_REQUEST_BYTES:
            return HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"At most {MAX_REQUEST_BYTES} bytes"
        return None

    def do_POST(self) -> None:
        """Answer one JSON-RPC request or batch."""
        refusal = self._refusal() or self._body_refusal()
        if refusal is not None:
            self.close_connection = True  # the body was not read
            self._send(refusal[0], {"error": refusal[1]})
            return
        body = self.rfile.read(int(self.headers["Content-Length"]))
        response = self.server.service.answer(body, self.headers.get(CLIENT_HEADER, ""))
        self._send(HTTPStatus.OK if response is not None else HTTPStatus.NO_CONTENT, response)

    def do_GET(self) -> None:
        """Send events (Server-Sent Events) until the client or the server goes away."""
        self.close_connection = True
        refusal = self._refusal()
        if refusal is None and self.path != "/events":
            refusal = HTTPStatus.NOT_FOUND, "There is only /events"
        if refusal is not None:
            self._send(refusal[0], {"error": refusal[1]})
            return
        events = self.server.service.hub.subscribe()
        try:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            while True:
                try:
                    event = events.get(timeout=HEARTBEAT_SECONDS)
                except queue.Empty:
                    self.wfile.write(b":\n\n")  # fails when the client is gone
                    continue
                if event is None:
                    return
                self.wfile.write(f"data: {json.dumps(event, default=str)}\n\n".encode())
        except OSError as exc:
            log.debug("serve: an event client is gone: %s", exc)
        finally:
            self.server.service.hub.unsubscribe(events)

    def _send(self, status: HTTPStatus, payload: Any) -> None:
        body = b"" if payload is None else json.dumps(payload, ensure_ascii=False, default=str).encode()
        self.send_response(status)
        if payload is not None:
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        """Log requests at debug level."""
        log.debug("serve: " + format, *args)


def write_state(path: Path, server: RpcServer) -> None:
    """Tell clients of this user the address and token; the file is never readable by others."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump({"url": server.url, "token": server.token}, f)
    tmp.replace(path)


def serve(cfg: MusicConfig, host: str, port: int, dry_run: bool = False) -> None:
    """
    Answer requests until SIGTERM or Ctrl+C.

    Raises:
        MusicctlError: If the address cannot be used.
    """
    service = Service(cfg.path, dry_run)
    try:
        server = RpcServer(service, host, port)
    except (OSError, OverflowError) as exc:
        raise MusicctlError(f"Cannot listen on {host}:{port}: {exc}") from exc
    if not _is_loopback(host):
        log.warning("Listening on %s: requests and the token cross the network unencrypted.", host)
    devnull = os.open(os.devnull, os.O_RDONLY)
    os.dup2(devnull, 0)  # no request may wait for the terminal the server was started from
    path = cfg.state_dir / STATE_FILENAME
    with server, on_stop(lambda: threading.Thread(target=server.shutdown).start()):
        service.app().context()  # load the library before the first request
        write_state(path, server)
        log.info("Serving %s (address and token: %s)", server.url, path)
        try:
            server.serve_forever()
        finally:
            _forget_state(path, server)
            service.close()
            try:
                with library_lock(cfg.state_dir, timeout=STOP_SECONDS):
                    pass  # let a request that is changing the library finish
            except LibraryBusyError as exc:
                log.warning("%s", exc)


def _is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def _forget_state(path: Path, server: RpcServer) -> None:
    """Remove the state file unless a newer server wrote it."""
    try:
        if json.loads(path.read_text(encoding="utf-8")).get("token") == server.token:
            path.unlink()
    except (OSError, ValueError) as exc:
        log.warning("Could not remove %s: %s", path, exc)
