"""Credential files must not be readable by other users."""

from __future__ import annotations

import stat
from pathlib import Path

from ..app import App
from ..core.secrets import SECRETS_PATH
from ..services.ytmusic import auth_file
from .base import CHECKS, Finding


class SecretsPermissionsCheck:
    """secrets.toml, the YouTube Music login, the Last.fm session and the `serve` token are mode 600."""

    name = "secrets"
    description = "Credential files are private (mode 600)"

    def _files(self, app: App) -> list[Path]:
        candidates = [
            SECRETS_PATH.expanduser(),
            auth_file(app.cfg),
            app.cfg.state_dir / "lastfm_session.json",
            app.cfg.state_dir / "serve.json",
        ]
        return [p for p in candidates if p.is_file()]

    def run(self, app: App) -> list[Finding]:
        """One finding per file readable by group/others."""
        return [
            Finding(self.name, "error", f"{p} is readable by other users", str(p), True)
            for p in self._files(app)
            if p.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO)
        ]

    def fix(self, app: App, findings: list[Finding]) -> int:
        """chmod 600."""
        for finding in findings:
            Path(finding.subject).chmod(0o600)
        return len(findings)


CHECKS.register("secrets", SecretsPermissionsCheck())
