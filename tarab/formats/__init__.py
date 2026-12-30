"""Playlist file formats. Importing this package registers every built-in format."""

from . import csv_format as csv_format
from . import jspf as jspf
from . import m3u as m3u
from . import pls as pls
from . import xspf as xspf
from .base import FORMATS as FORMATS
from .base import PlaylistFormat as PlaylistFormat
from .base import TrackRef as TrackRef
from .base import format_for_path as format_for_path
