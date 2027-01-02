"""Credential files must not be readable by other users."""

from __future__ import annotations

from pathlib import Path

from ..app import App
from ..core.secrets import SECRETS_PATH
from ..platform.files import others_have_rights
from ..services.ytmusic import auth_file
from .base import CHECKS, Finding

REPAIR = "The repair makes it readable for you alone."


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
            Finding(self.name, "error", f"Others on this computer can read {p}.", str(p), True, advice=REPAIR)
            for p in self._files(app)
            if others_have_rights(p)
        ]

    def fix(self, app: App, findings: list[Finding]) -> int:
        """chmod 600."""
        for finding in findings:
            Path(finding.subject).chmod(0o600)
        return len(findings)


CHECKS.register("secrets", SecretsPermissionsCheck())
