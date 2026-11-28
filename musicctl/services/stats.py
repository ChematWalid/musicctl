"""Library size and listening statistics."""

from __future__ import annotations

from typing import Any

from ..core.config import MusicConfig
from ..core.naming import AUDIO_EXTENSIONS
from ..core.store import PlaylistStore
from ..history import HISTORY
from ..history.stats import analyze


def gather_library_stats(
    cfg: MusicConfig, store: PlaylistStore, top_n: int = 10, source: str = "cliamp"
) -> dict[str, Any]:
    """Collect track count, disk usage, playlist counts, and listening stats."""
    track_files = (
        [p for p in cfg.tracks_dir.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS]
        if cfg.tracks_dir.is_dir()
        else []
    )
    total_bytes = sum(p.stat().st_size for p in track_files)
    playlists = [{"name": name, "tracks": len(store.load(name))} for name in store.names()]

    hist = analyze(HISTORY.get(source).plays(cfg), top_n=top_n)
    return {
        "tracks_dir": str(cfg.tracks_dir),
        "unique_tracks": len(track_files),
        "total_mib": round(total_bytes / (1024**2), 1),
        "playlists": playlists,
        "history_source": source,
        "total_plays": hist.total_plays,
        "top_tracks": [{"track": t, "plays": c} for t, c in hist.top_tracks],
        "top_artists": [{"artist": a, "plays": c} for a, c in hist.top_artists],
    }
