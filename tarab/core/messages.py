"""What the log says to people, with the action that a message leads to."""

from __future__ import annotations

import logging

from ..actions import Action, with_command
from ..errors import MusicctlError


def action_of(record: logging.LogRecord) -> Action:
    """The `action` in the `extra` of a message, else that of an error which it tells."""
    given: Action = getattr(record, "action", "")
    told = record.args if isinstance(record.args, tuple) else ()
    return given or next((it.action for it in told if isinstance(it, MusicctlError) and it.action), "")


class TerminalFormatter(logging.Formatter):
    """Puts the command of the action after the text, or the `command` in the `extra` of the message."""

    def format(self, record: logging.LogRecord) -> str:
        """The message as a terminal shows it."""
        text = with_command(super().format(record), action_of(record))
        command: str = getattr(record, "command", "")
        return f"{text}\n  {command}" if command else text
