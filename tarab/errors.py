"""Typed exceptions. Each carries the process exit code the CLI should return."""

from __future__ import annotations

from pathlib import Path

from .actions import Action

EXIT_PARTIAL = 1
EXIT_USAGE = 2
EXIT_BUSY = 3
EXIT_CANCELLED = 130


class TarabError(Exception):
    """
    Base class for expected, user-facing failures.

    Args:
        action: What helps, beside the text.
    """

    exit_code: int = EXIT_PARTIAL
    action: Action = ""

    def __init__(self, *args: object, action: Action = "") -> None:
        super().__init__(*args)
        if action:
            self.action = action


MusicctlError = TarabError
"""What plugins from before 0.5.0 call it."""


class UsageError(TarabError):
    """Invalid or incomplete command-line input."""

    exit_code = EXIT_USAGE


class ProgramMissingError(TarabError):
    """
    A program that Tarab uses is not installed.

    Args:
        program: Its name among those of the setup. When it is there, the same command can run again as it is; ""
            says that this one cannot.
    """

    action: Action = "install_programs"

    def __init__(self, *args: object, program: str = "", action: Action = "") -> None:
        super().__init__(*args, action=action)
        self.program = program


class NoPlayerError(ProgramMissingError, UsageError):
    """Nothing is installed that can play."""

    exit_code = EXIT_USAGE


class BrokenConfigError(UsageError, ValueError):
    """
    The config file is there, but it is no TOML, or a table in it is none.

    Args:
        sentence: What is wrong, for everybody, with the file.
        detail: The words of the parser, for who knows them.
    """

    def __init__(self, sentence: str, detail: str, action: Action = "") -> None:
        super().__init__(f"{sentence} ({detail})", action=action)
        self.sentence, self.detail = sentence, detail


class SettingError(UsageError, ValueError):
    """
    The config file has a value that a setting cannot have, or lacks one that is needed.

    Args:
        setting: Its key, such as `phone.port`: the GUI opens the settings there.
        what: What is wrong with it, after its name.
    """

    action: Action = "edit_settings"

    def __init__(self, setting: str, what: str) -> None:
        super().__init__(f"Config key {setting} {what}")
        self.setting = setting


class LineError(UsageError):
    """
    A line of a text cannot be used.

    Args:
        line: Its number, counted from 1: the GUI puts the cursor there.
        what: What is wrong with it, after its number.
    """

    def __init__(self, line: int, what: str) -> None:
        super().__init__(f"Line {line} {what}")
        self.line = line


class UnknownNameError(UsageError, LookupError):
    """A name in the config or on the command line matches no registered implementation."""


class NameTakenError(UsageError):
    """Something else has the name that was given, and would be lost."""


class PlaylistNotFoundError(TarabError, FileNotFoundError):
    """A playlist that must already exist was not found."""

    exit_code = EXIT_USAGE


class DownloadError(TarabError):
    """A song could not be downloaded, or a search for it failed."""


class FullDiskError(TarabError):
    """
    There is no space left. It is no `DownloadError`: another song or video would not help.

    Args:
        path: What could not be written (None: not known).
    """

    action = "full_disk"

    def __init__(self, path: object = None) -> None:
        super().__init__(f"The disk is full: {path} cannot be written." if path else "The disk is full.")


class FileInUseError(TarabError, PermissionError):
    """A file cannot be replaced or deleted because another program has it open."""


class UnusableFileError(TarabError):
    """
    A file is damaged, or cannot be written or deleted. Only the user can change that: rights are left alone.

    Args:
        folder: Where it is: the GUI opens it.
    """

    folder: str

    def __init__(self, text: str, folder: object) -> None:
        super().__init__(text)
        self.folder = str(folder)


class DamagedSecretsError(UnusableFileError, UsageError):
    """The file of the keys and passwords is damaged. The text tells nothing of what is in it."""


class UnreadableError(TarabError):
    """
    A file is there, but cannot be read.

    It is no `OSError` on purpose: who takes a missing or damaged file for an empty one must not do so
    with this one, and then save the empty one over it.
    """

    folder: str

    def __init__(self, path: object, cause: OSError) -> None:
        self.reason = cause.strerror or str(cause)
        self.folder = str(Path(str(path)).parent)
        super().__init__(f"{path} cannot be read: {self.reason}.")


class NothingYetError(TarabError):
    """What a new user meets: there is nothing yet that the command could use. The activity log has it as no failure."""


class NoTimersError(TarabError):
    """Nothing on this computer can run Tarab by itself: that is no fault, and trying again does not help."""


class CancelledError(TarabError):
    """The user cancelled an interactive prompt."""

    exit_code = EXIT_PARTIAL
