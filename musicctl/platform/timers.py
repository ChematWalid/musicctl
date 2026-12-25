"""What the system runs by itself, once a day or all the time."""

import sys

if sys.platform == "win32":
    from .windows.timers import (
        disable,
        enable,
        print_old_timer,
        restart,
        started_by_timer,
        state,
        where_to_look,
    )
else:
    from .posix.timers import (
        disable,
        enable,
        print_old_timer,
        restart,
        started_by_timer,
        state,
        where_to_look,
    )

__all__ = ["disable", "enable", "print_old_timer", "restart", "started_by_timer", "state", "where_to_look"]
