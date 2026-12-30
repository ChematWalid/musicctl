"""Other programs: which one it is, and ending one with all that it started."""

import sys

if sys.platform == "win32":
    from .windows.processes import STOP_SIGNALS, Family, identity, low_priority, running, start_apart
else:
    from .posix.processes import STOP_SIGNALS, Family, identity, low_priority, running, start_apart

__all__ = ["STOP_SIGNALS", "Family", "identity", "low_priority", "running", "start_apart"]
