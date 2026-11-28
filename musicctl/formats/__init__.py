"""Playlist file formats. Importing this package registers every built-in codec."""

from . import m3u as m3u
from .base import CODECS as CODECS
from .base import PlaylistCodec as PlaylistCodec
from .base import codec_for_path as codec_for_path
