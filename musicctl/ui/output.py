"""Command output: JSON for machines, text for humans, nothing when quiet."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Output:
    """Writes a command's result to stdout in the mode chosen on the command line."""

    json_mode: bool = False
    quiet: bool = False

    @property
    def shows_progress(self) -> bool:
        """Whether interactive progress bars are appropriate."""
        return not self.json_mode and not self.quiet

    def emit(self, payload: Any, message: str) -> None:
        """Print `payload` as JSON in JSON mode, else `message` unless quiet."""
        if self.json_mode:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        elif not self.quiet:
            print(message)
