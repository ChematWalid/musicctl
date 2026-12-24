"""What clients can ask of musicctl, and the answers."""

from __future__ import annotations

import inspect
import itertools
import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from .. import __version__
from ..app import App, open_app
from ..cli import build_parser, dispatch, refuse_secret_value
from ..commands import COMMANDS
from ..core.config import MusicConfig, load_config, resolve_config_path
from ..core.jobs import Job, JobCancelled, report
from ..errors import EXIT_PARTIAL, BrokenConfigError, MusicctlError, UsageError
from ..events import EventHub
from ..language.expr import FIELDS
from ..ops.config_file import last_good
from ..query.stages import STAGES, RaisingParser, Stage
from ..services import phone
from ..settings import secrets
from ..smart.warm import WarmContext
from ..ui.output import Output
from .jobs import JobLog, Request, ServerJob, client_name
from .rpc import INVALID_PARAMS, INVALID_REQUEST, METHOD_NOT_FOUND, PARSE_ERROR, bad_params, failure

log = logging.getLogger("musicctl")


STOP_SECONDS = 30
JOBS_KEPT = 20
"""Those that have ended."""


class Service:
    """The methods clients can call."""

    def __init__(self, config: Path | None = None, dry_run: bool = False) -> None:
        """`given` is only a file that was named: the default one may be missing."""
        self.config = resolve_config_path(config)
        self.given = self.config if config else None
        self.dry_run = dry_run
        self.parser = build_parser(RaisingParser)
        self.methods: dict[str, Callable[..., Any]] = {
            "capabilities": self.capabilities,
            "query": self.query,
            "command": self.command,
            "start": self.start,
            "cancel": self.cancel,
            "jobs": self.list_jobs,
            "secret": self.secret,
            "phone_password": self.phone_password,
        }
        self.hub = EventHub(self._library_config)
        self._jobs: dict[int, ServerJob] = {}
        self._idents = itertools.count(1)
        self._jobs_lock = threading.Lock()
        self._first = Request(self.hub.publish)
        self._loader = threading.Thread(target=self._load, daemon=True)
        self._closing = False
        self._lock = threading.Lock()
        self._app: App | None = None
        self._config_mtime: int | None = None

    def app(self) -> App:
        """
        The library with warm data, opened again when the config file changed.

        Without its file the config would fall back to the default library, so the open one is kept.
        """
        with self._lock:
            mtime = self.config.stat().st_mtime_ns if self.config.is_file() else None
            if self._app is None or (mtime is not None and mtime != self._config_mtime):
                opened = open_app(load_config(self.given))
                self._app = replace(opened, warm=WarmContext(), interactive=False)
                self._config_mtime = mtime
            return self._app

    def load(self) -> None:
        """Read the library in the background, before somebody needs it. Clients hear how far it is."""
        self._loader.start()

    def _load(self) -> None:
        try:
            with self._first.active():
                self.app().context(report)
        except JobCancelled:
            log.debug("The server stops before the library is read.")
        except (MusicctlError, OSError, ValueError) as exc:
            log.warning("Cannot read the library: %s", exc)

    def _library_config(self) -> MusicConfig:
        """The config in use; a file that became invalid is reported by requests, not by the event stream."""
        try:
            return self.app().cfg
        except (MusicctlError, OSError, ValueError) as exc:
            if self._app is None and isinstance(exc, BrokenConfigError):
                return last_good(self.config)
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
        return self._run(args, Request(self.hub.publish))

    def start(self, args: list[str], title: str = "") -> dict[str, Any]:
        """
        Run a musicctl command line in the background; progress and result come as events.

        `title` is what the activity log calls it, where it has the id `entry`.
        """
        with self._jobs_lock:
            if self._closing:
                raise UsageError("The server is stopping.")
            job = ServerJob(next(self._idents), self.hub.publish, title)
            finished = [ident for ident, old in self._jobs.items() if old.envelope is not None]
            for ident in finished[:-JOBS_KEPT]:
                del self._jobs[ident]
            self._jobs[job.ident] = job
            job.thread = threading.Thread(target=self._work, args=(args, job), daemon=True)
            job.thread.start()
        return {"job": job.ident, "entry": job.entry}

    def _work(self, args: list[str], job: ServerJob) -> None:
        handler = JobLog(job)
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

    def secret(self, key: str, value: str = "", clear: bool = False) -> dict[str, Any]:
        """Save the key or password `value` for `key`, or remove it; returns whether it is set. No event, no log."""
        if clear and value:
            raise UsageError("Either a value or clear.")
        try:
            return secrets.change(self.app().cfg, key, None if clear else value, self.dry_run)
        except MusicctlError as exc:
            problem = str(exc)
        except (OSError, ValueError):
            problem = "The config file cannot be read. Nothing was changed."
        raise UsageError(problem)

    def phone_password(self) -> dict[str, str]:
        """Make a new password for the app on the phone and return it with the user. No event, no log."""
        if self.dry_run:
            raise UsageError("Nothing is changed in a dry run.")
        try:
            return phone.new_password(self.app().cfg)
        except MusicctlError as exc:
            problem = str(exc)
        except (OSError, ValueError):
            problem = "The config file cannot be read. Nothing was changed."
        raise UsageError(problem)

    def close(self) -> None:
        """Cancel the running jobs, wait until they have stopped, and end the event streams."""
        with self._jobs_lock:
            self._closing = True
            running = [j for j in self._jobs.values() if j.envelope is None]
        for job in (self._first, *running):
            job.cancel()
        deadline = time.monotonic() + STOP_SECONDS
        for thread in (self._loader, *(job.thread for job in running)):
            if thread is not None and thread.is_alive():
                thread.join(max(0.0, deadline - time.monotonic()))
        self.hub.close()

    def _run(self, args: list[str], job: Job) -> dict[str, Any]:
        with job.active():
            return self._envelope(args)

    def _envelope(self, args: list[str]) -> dict[str, Any]:
        """
        `config` reports the path as it was given. `--help` and `--version` raise `SystemExit`, also
        inside of a pipeline. One request must not take the server down.
        """
        out = Output(json_mode=True, command="")
        try:
            refuse_secret_value(args)
            out.command = args[0] if args else ""
            parsed = self.parser.parse_args(args)
            out.command = parsed.spec.name
            out.dry_run = parsed.dry_run = parsed.dry_run or self.dry_run
            if parsed.config is not None:
                raise UsageError("The config file is chosen when the server starts.")
            parsed.config = self.given
            if parsed.spec.is_interactive(parsed):
                raise UsageError(f"{parsed.spec.name} needs a terminal; it is not available here.")
            code, error = dispatch(parsed, args, out, self.app)
            return out.envelope(code, error)
        except MusicctlError as exc:
            return out.envelope(exc.exit_code, exc)
        except SystemExit:
            return out.envelope(2, UsageError("Help is not available here; call `capabilities`."))
        except Exception as exc:
            log.exception("Request failed")
            return out.envelope(EXIT_PARTIAL, exc)

    def answer(self, body: bytes, client: str = "") -> Any:
        """The JSON-RPC response to a request or batch of `client`; None when nothing is to be answered."""
        token = client_name.set(client)
        try:
            return self._answer(body)
        finally:
            client_name.reset(token)

    def _answer(self, body: bytes) -> Any:
        try:
            request = json.loads(body)
        except (ValueError, RecursionError):
            return failure(None, PARSE_ERROR, "Invalid JSON")
        if not isinstance(request, list):
            return self._answer_one(request)
        if not request:
            return failure(None, INVALID_REQUEST, "Empty batch")
        return [r for r in map(self._answer_one, request) if r is not None] or None

    def _answer_one(self, request: Any) -> dict[str, Any] | None:
        """A `UsageError` here is one of the request; commands put theirs in the envelope."""
        if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
            return failure(None, INVALID_REQUEST, 'Expected an object with "jsonrpc": "2.0"')
        ident, name, params = request.get("id"), request.get("method"), request.get("params", {})
        if not isinstance(name, str) or not isinstance(ident, str | int | float | None):
            return failure(None, INVALID_REQUEST, "Bad method or id")
        method = self.methods.get(name)
        if method is None:
            response = failure(ident, METHOD_NOT_FOUND, f"Unknown method (known: {', '.join(self.methods)})")
        elif problem := bad_params(method, params):
            response = failure(ident, INVALID_PARAMS, problem)
        else:
            try:
                response = {"jsonrpc": "2.0", "id": ident, "result": method(**params)}
            except UsageError as exc:
                response = failure(ident, INVALID_PARAMS, str(exc))
        return response if "id" in request else None


def _usage(name: str, stage: Stage) -> str:
    if stage.configure is None:
        return f"{name} FILTER"
    parser = RaisingParser(prog=name, add_help=False)
    stage.configure(parser)
    return " ".join(parser.format_usage().removeprefix("usage: ").split())
