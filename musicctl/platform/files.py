"""Replacing and deleting files, and who may read them."""

import sys

if sys.platform == "win32":
    from .windows.files import (
        make_private_folder,
        move,
        others_can_read,
        others_have_rights,
        remove,
        remove_tree,
        replace,
        set_mode,
        settle,
        settle_all,
        untrusted,
    )
else:
    from .posix.files import (
        make_private_folder,
        move,
        others_can_read,
        others_have_rights,
        remove,
        remove_tree,
        replace,
        set_mode,
        settle,
        settle_all,
        untrusted,
    )

__all__ = [
    "make_private_folder",
    "move",
    "others_can_read",
    "others_have_rights",
    "remove",
    "remove_tree",
    "replace",
    "set_mode",
    "settle",
    "settle_all",
    "untrusted",
]
