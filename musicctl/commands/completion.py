"""
`musicctl completion zsh|bash|tcsh`: print a shell completion script.

Besides commands and flags, the script completes live values: playlist names
(`musicctl list --names`), smart playlist names, sinks, sources and scrobble targets.
Completers are attached here, by argument name, so new commands get them for free.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import shtab

from ..errors import UsageError
from ..services.modes import MUTES
from ..services.place import SHUFFLES, SOURCE_KINDS
from ..services.player_settings import REPEATS
from ..services.queue import CHANGES
from ..sinks import SINKS
from ..sources import SOURCES
from .base import CommandSpec, Context, register

PLAYLIST_DESTS = frozenset(
    {
        "playlist",
        "playlists",
        "sources",
        "source",
        "dest",
        "dest_flag",
        "first",
        "second",
        "out",
        "exclude",
        "from_playlist",
        "from_playlists",
    }
)
NOT_PLAYLISTS = frozenset({("sync", "playlist")})
"""`sync --playlist` takes addresses."""

ZSH_PREAMBLE = """
_musicctl_playlists() {
  local -a pls; pls=("${(@f)$(musicctl list --names 2>/dev/null)}")
  _wanted playlists expl playlist compadd -a pls
}
_musicctl_smart() {
  local -a names; names=("${(@f)$(musicctl smart list 2>/dev/null)}")
  _wanted smart expl 'smart playlist' compadd -a names
}
_musicctl_themes() {
  local -a names; names=("${(@f)$(musicctl theme list --names 2>/dev/null)}")
  if [[ ${words[(r)import]} == import ]]; then _files; else _wanted themes expl theme compadd -a names; fi
}
_musicctl_sinks() { _wanted sinks expl sink compadd -- %(sinks)s }
_musicctl_sources() { _wanted sources expl source compadd -- %(sources)s }
_musicctl_scrobble_targets() { _wanted targets expl target compadd -- listenbrainz lastfm }
_musicctl_shuffles() { _wanted modes expl mode compadd -- %(shuffles)s }
_musicctl_origins() { _wanted origins expl source compadd -S "" -- %(origins)s }
_musicctl_player_values() {
  case ${words[(r)(shuffle|repeat|mute|queue)]} in
    shuffle) _musicctl_shuffles ;;
    repeat) _wanted modes expl mode compadd -- %(repeats)s ;;
    mute) _wanted modes expl mode compadd -- %(mutes)s ;;
    queue) _wanted actions expl action compadd -- %(changes)s ;;
  esac
}
"""

BASH_PREAMBLE = """
_musicctl_playlists() { local IFS=$'\\n'; compgen -W "$(musicctl list --names 2>/dev/null)" -- "$1"; }
_musicctl_smart() { local IFS=$'\\n'; compgen -W "$(musicctl smart list 2>/dev/null)" -- "$1"; }
_musicctl_themes() {
  case " ${COMP_WORDS[*]} " in
    *" import "*) compgen -f -- "$1" ;;
    *) local IFS=$'\\n'; compgen -W "$(musicctl theme list --names 2>/dev/null)" -- "$1" ;;
  esac
}
_musicctl_sinks() { compgen -W "%(sinks)s" -- "$1"; }
_musicctl_sources() { compgen -W "%(sources)s" -- "$1"; }
_musicctl_scrobble_targets() { compgen -W "listenbrainz lastfm" -- "$1"; }
_musicctl_shuffles() { compgen -W "%(shuffles)s" -- "$1"; }
_musicctl_origins() { compgen -W "%(origins)s" -- "$1"; }
_musicctl_player_values() {
  case " ${COMP_WORDS[*]} " in
    *" shuffle "*) _musicctl_shuffles "$1" ;;
    *" repeat "*) compgen -W "%(repeats)s" -- "$1" ;;
    *" mute "*) compgen -W "%(mutes)s" -- "$1" ;;
    *" queue "*) compgen -W "%(changes)s" -- "$1" ;;
  esac
}
"""


def _completer(name: str) -> dict[str, str]:
    return {"zsh": f"_musicctl_{name}", "bash": f"_musicctl_{name}"}


SPECIAL: dict[tuple[str, str], str] = {
    ("smart", "names"): "smart",
    ("theme", "theme"): "themes",
    ("theme", "source"): "themes",
    ("players", "only"): "sinks",
    ("sync", "sources"): "sources",
    ("scrobble", "targets"): "scrobble_targets",
    ("play", "shuffle"): "shuffles",
    ("play", "source"): "origins",
    ("player", "values"): "player_values",
}


def attach_completers(parser: argparse.ArgumentParser) -> None:
    """
    Set shtab `complete` hints on every subcommand argument that takes a known kind of value.

    Fixed choices complete themselves.
    """
    for action in parser._actions:
        if not isinstance(action, argparse._SubParsersAction):
            continue
        for command, sub in action.choices.items():
            for arg in sub._actions:
                if arg.choices:
                    continue
                kind = SPECIAL.get((command, arg.dest))
                if kind is None and arg.dest in PLAYLIST_DESTS and (command, arg.dest) not in NOT_PLAYLISTS:
                    kind = "playlists"
                if kind:
                    arg.complete = _completer(kind)
                elif arg.dest in ("files", "file", "output", "config"):
                    arg.complete = shtab.FILE


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `completion`."""
    p.add_argument("shell", choices=["zsh", "bash", "tcsh"], help="Shell to generate for")
    p.add_argument(
        "--install",
        action="store_true",
        help="zsh: write to ~/.zsh/completions/_musicctl (bash: ~/.local/share/bash-completion/completions/musicctl)",
    )


INSTALL_PATHS = {
    "zsh": Path("~/.zsh/completions/_musicctl"),
    "bash": Path("~/.local/share/bash-completion/completions/musicctl"),
}


def script(shell: str) -> str:
    """
    The completion script for `shell`.

    The parser is imported here, since the module `cli` imports this package.
    """
    from ..cli import build_parser

    parser = build_parser()
    attach_completers(parser)
    words = {
        "sinks": SINKS.names(),
        "sources": SOURCES.names(),
        "shuffles": SHUFFLES,
        "origins": [kind if kind == "library" else f"{kind}:" for kind in SOURCE_KINDS],
        "repeats": REPEATS,
        "mutes": (*MUTES, "toggle"),
        "changes": CHANGES,
    }
    values = {name: " ".join(them) for name, them in words.items()}
    preamble = {"zsh": ZSH_PREAMBLE, "bash": BASH_PREAMBLE}.get(shell, "") % values
    return shtab.complete(parser, shell=shell, preamble=preamble)


def run(ctx: Context) -> int:
    """Print or install the script."""
    text = script(ctx.args.shell)
    if not ctx.args.install:
        ctx.out.emit_text({"shell": ctx.args.shell, "text": text}, text)
        return 0
    target = INSTALL_PATHS.get(ctx.args.shell)
    if target is None:
        raise UsageError(f"--install knows no place for {ctx.args.shell}. Without it the script is printed.")
    target = target.expanduser()
    if not ctx.dry_run:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    hint = "rm -f ~/.zcompdump* && exec zsh" if ctx.args.shell == "zsh" else "exec bash"
    ctx.out.emit({"installed": str(target)}, f"Installed {target}. Reload your shell: {hint}")
    return 0


COMMAND = register(
    CommandSpec(
        "completion",
        "Print or install a shell completion script (zsh, bash, tcsh)",
        configure,
        run,
        mutates=False,
        without_library=("*",),
        title=lambda args: f"Install the {args.shell} completion" if args.install else "",
    )
)
