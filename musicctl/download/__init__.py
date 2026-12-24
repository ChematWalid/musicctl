"""Resolving and downloading audio into `Tracks/`."""

from .progress import ProgressCallback as ProgressCallback
from .resolver import SPOTDL as SPOTDL
from .resolver import YOUTUBE as YOUTUBE
from .resolver import resolve_and_download as resolve_and_download
from .resolver import written_by_others as written_by_others
from .same_song import NoSameSongError as NoSameSongError
from .same_song import refusal as refusal
from .same_song import way_out as way_out
