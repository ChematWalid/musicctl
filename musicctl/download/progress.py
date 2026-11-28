"""Progress callback type shared by downloaders."""

from __future__ import annotations

from collections.abc import Callable

type ProgressCallback = Callable[[float, str], None]
"""Called as `on_progress(percent_0_to_100, stage_description)`."""
