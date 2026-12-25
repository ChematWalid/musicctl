"""Reading, replacing and deleting files, and who may read them."""

import sys

if sys.platform == "win32":
    from .windows.files import (
        can_change,
        make_private_folder,
        move,
        open_itself,
        others_can_read,
        others_have_rights,
        read_bytes,
        remove,
        remove_tree,
        replace,
        set_mode,
        settle,
        settle_all,
        settle_folder,
        settle_rename,
        trade,
        untrusted,
    )
else:
    from .posix.files import (
        can_change,
        make_private_folder,
        move,
        open_itself,
        others_can_read,
        others_have_rights,
        read_bytes,
        remove,
        remove_tree,
        replace,
        set_mode,
        settle,
        settle_all,
        settle_folder,
        settle_rename,
        trade,
        untrusted,
    )

__all__ = [
    "can_change",
    "make_private_folder",
    "move",
    "open_itself",
    "others_can_read",
    "others_have_rights",
    "read_bytes",
    "remove",
    "remove_tree",
    "replace",
    "set_mode",
    "settle",
    "settle_all",
    "settle_folder",
    "settle_rename",
    "trade",
    "untrusted",
]
