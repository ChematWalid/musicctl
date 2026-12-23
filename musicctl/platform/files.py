"""Who may read and change a file."""

from .posix.files import make_private_folder, others_can_read, others_have_rights, set_mode, untrusted

__all__ = ["make_private_folder", "others_can_read", "others_have_rights", "set_mode", "untrusted"]
