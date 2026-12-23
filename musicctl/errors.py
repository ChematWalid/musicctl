"""Typed exceptions. Each carries the process exit code the CLI should return."""

from __future__ import annotations

EXIT_OK = 0
EXIT_PARTIAL = 1
EXIT_USAGE = 2
EXIT_BUSY = 3
EXIT_CANCELLED = 130


class MusicctlError(Exception):
    """Base class for expected, user-facing failures."""

    exit_code: int = EXIT_PARTIAL


class UsageError(MusicctlError):
    """Invalid or incomplete command-line input."""

    exit_code = EXIT_USAGE


class UnknownNameError(UsageError, LookupError):
    """A name in the config or on the command line matches no registered implementation."""


class PlaylistNotFoundError(MusicctlError, FileNotFoundError):
    """A playlist that must already exist was not found."""

    exit_code = EXIT_USAGE


class FileInUseError(MusicctlError, PermissionError):
    """A file cannot be replaced or deleted because another program has it open."""


class CancelledError(MusicctlError):
    """The user cancelled an interactive prompt."""

    exit_code = EXIT_PARTIAL
