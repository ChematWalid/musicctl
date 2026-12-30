"""An argument parser for programs, which gets its errors as exceptions."""

from __future__ import annotations

import argparse
from typing import Any, NoReturn

from .errors import UsageError


class RaisingParser(argparse.ArgumentParser):
    """Raises `UsageError` instead of ending the process."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Without colour: Python 3.14 would put escape codes into the message."""
        super().__init__(*args, **kwargs)
        self.color = False

    def error(self, message: str) -> NoReturn:
        """Report a bad argument."""
        raise UsageError(f"{self.prog}: {message} ({' '.join(self.format_usage().split())})")
