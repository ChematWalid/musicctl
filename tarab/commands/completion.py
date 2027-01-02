"""
`tarab completion zsh|bash|tcsh`: print a shell completion script.

The script knows the commands and flags. For everything else it asks `tarab completion values KIND`, so that it
offers what there is now: see `completion_values`. Which kind fits is said here, by argument name, so that new
commands get theirs for free.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import shtab

from ..errors import UsageError
from ..language.expr import FIELDS, OPTION
from ..platform.former import NAME as FORMER
from .base import CommandSpec, Context, register
from .completion_values import KINDS, field_kind, values

OF_DEST = {
    **dict.fromkeys(
        (
            "playlist",
            "playlists",
            "sources",
            "source",
            "dest",
            "dest_flag",
            "first",
            "second",
            "into",
            "out",
            "exclude",
        ),
        "playlists",
    ),
    **dict.fromkeys(("from_playlist", "from_playlists", "save"), "playlists"),
    "album": "albums",
    "artist": "artists",
    "artists": "artists",
    "at": "positions",
    "genre": "genres",
    "genres": "genres",
    "remote": "services",
    "song": "songs",
    "title": "titles",
    "track": "songs",
    "tracks": "songs",
    "where": "filter",
    "year": "years",
}
"""The kind of value for an argument with this name, in any command that `SPECIAL` does not name."""

SPECIAL: dict[tuple[str, str], str] = {
    ("album", "name"): "albums",
    ("artist", "name"): "artists",
    ("config", "key"): "keys",
    ("config", "value"): "setting_values",
    ("cover", "files"): "songs",
    ("doctor", "only"): "checks",
    ("like", "files"): "songs",
    ("play", "shuffle"): "shuffles",
    ("play", "source"): "origins",
    ("player", "player"): "players",
    ("player", "values"): "player_values",
    ("players", "only"): "sinks",
    ("playlist", "to"): "positions",
    ("query", "text"): "program",
    ("recommend", "seed"): "seeds",
    ("recommend", "urls"): "weekdays",
    ("remove", "second"): "songs_of_playlist",
    ("reveal", "file"): "songs",
    ("scrobble", "source"): "history",
    ("scrobble", "targets"): "scrobble_targets",
    ("search", "words"): "words",
    ("slice", "match"): "titles",
    ("smart", "names"): "smart",
    ("stats", "sections"): "sections",
    ("sync", "bitrate"): "download_bitrates",
    ("sync", "playlist"): "",
    ("sync", "sources"): "sources",
    ("tag", "file"): "songs",
    ("theme", "set"): "theme_fields",
    ("theme", "source"): "themes",
    ("theme", "theme"): "themes",
    ("timer", "at"): "",
    ("undo", "batch"): "batches",
    ("undo", "lyrics"): "songs",
    ("undo", "tags"): "songs",
    ("undo", "to"): "versions",
    ("unlike", "files"): "songs",
    ("unpin", "filename"): "pins",
    ("watch", "targets"): "scrobble_targets",
    ("wrapped", "only"): "chapters",
    ("wrapped", "year"): "",
}
"""Where the name of an argument alone would say something else, or nothing ("": there is nothing to offer)."""

FILES = ("files", "file", "from_file", "image", "output", "config", "headers_file")
FOLDERS = ("folder", "look", "add")

ZSH_PREAMBLE = """
_tarab_values() {
  local expl; local -a found open
  found=("${(@f)$(tarab completion values "$1" -- "${(@Q)words[1,CURRENT]}" 2>/dev/null)}")
  open=("${(@M)found:#*[:=<>]}")
  found=("${(@)found:#(|*[:=<>])}")
  [[ $1 == (filter|program) ]] && set -- "$1" -U
  _description values expl "${1//_/ }"
  compadd "$expl[@]" ${@[2]} -a found
  compadd "$expl[@]" ${@[2]} -S '' -a open
}
"""
"""
What ends with a sign goes on, so no blank comes after it. For a theme to import, files are offered.

In a filter, quotes can come before what was typed (`genre:D`, `genre:"Dream Pop"`): with `-U` zsh takes what fits
from tarab instead of comparing again.
"""
ZSH_KIND = "_tarab_{0}() {{ _tarab_values {0} }}\n"
ZSH_THEMES = """
_tarab_themes() {
  if [[ ${words[(r)import]} == import ]]; then _files; else _tarab_values themes; fi
}
"""

BASH_PREAMBLE = """
_tarab_values() {
  local typed=${2//\\\\/} line
  while IFS= read -r line; do
    line=${line%$'\\r'}
    [[ $line == "$typed"* ]] && printf '%q\\n' "$line"
  done < <(tarab completion values "$1" -- "${COMP_WORDS[@]:0:COMP_CWORD+1}" 2>/dev/null)
}
"""
"""`compgen -W` would run what is between `$(` and `)` in the name of a song."""
BASH_KIND = '_tarab_{0}() {{ _tarab_values {0} "$1"; }}\n'
BASH_THEMES = """
_tarab_themes() {
  case " ${COMP_WORDS[*]} " in
    *" import "*) compgen -f -- "$1" ;;
    *) _tarab_values themes "$1" ;;
  esac
}
"""


def _preamble(shell: str) -> str:
    first, each, themes = {
        "zsh": (ZSH_PREAMBLE, ZSH_KIND, ZSH_THEMES),
        "bash": (BASH_PREAMBLE, BASH_KIND, BASH_THEMES),
    }[shell]
    return first + "".join(each.format(kind) for kind in KINDS if kind != "themes") + themes


def kind_of(command: str, dest: str) -> str:
    """What to offer for the argument `dest` of `command`: one of `KINDS`, or "" when nothing is known."""
    if dest.startswith(OPTION):
        return field_kind(dest.removeprefix(OPTION))
    return SPECIAL.get((command, dest), OF_DEST.get(dest, ""))


def _describe(arg: argparse.Action) -> None:
    """What shtab needs: it leaves out options without a help, and zsh takes a colon in a name for its own."""
    if arg.dest.startswith(OPTION):
        arg.help = FIELDS.get(arg.dest.removeprefix(OPTION)).help
    if isinstance(arg.metavar, str):
        arg.metavar = arg.metavar.replace(":", " ")


def attach_completers(parser: argparse.ArgumentParser) -> None:
    """
    Set shtab `complete` hints on every subcommand argument that takes a known kind of value.

    Fixed choices complete themselves. An alias has the parser of its command, which comes first.
    """
    for action in parser._actions:
        if not isinstance(action, argparse._SubParsersAction):
            continue
        done: set[int] = set()
        for command, sub in action.choices.items():
            if id(sub) in done:
                continue
            done.add(id(sub))
            for arg in sub._actions:
                _describe(arg)
                if arg.choices or arg.nargs == 0:
                    continue
                if kind := kind_of(command, arg.dest):
                    arg.complete = {shell: f"_tarab_{kind}" for shell in ("zsh", "bash")}
                elif arg.dest in FILES:
                    arg.complete = shtab.FILE
                elif arg.dest in FOLDERS:
                    arg.complete = shtab.DIRECTORY


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `completion`."""
    p.add_argument(
        "shell",
        choices=["zsh", "bash", "tcsh", "values"],
        help="Shell to generate for; values: what it asks for",
    )
    p.add_argument("kind", nargs="?", choices=sorted(KINDS), metavar="KIND", help="values: what is wanted")
    p.add_argument("words", nargs="*", metavar="WORD", help="values: the command line so far, after --")
    p.add_argument(
        "--install",
        action="store_true",
        help="zsh: write to ~/.zsh/completions/_tarab (bash: ~/.local/share/bash-completion/completions/tarab)",
    )


FORMER_COMMAND = {
    "zsh": f'\n_shtab_{FORMER}() {{ _shtab_tarab "$@" }}\n',
    "bash": f"\ncomplete -o bashdefault -F _shtab_tarab {FORMER}\n",
}
"""For the second command, also where the completion was installed when it was the only one."""

INSTALL_PATHS = {
    "zsh": Path("~/.zsh/completions/_tarab"),
    "bash": Path("~/.local/share/bash-completion/completions/tarab"),
}
LOADERS = {
    "zsh": f"""#compdef tarab {FORMER}
eval "$(tarab completion zsh)"
(( $+functions[_shtab_tarab] )) && compdef _shtab_tarab tarab {FORMER} && _shtab_tarab "$@"
""",
    "bash": 'eval "$(tarab completion bash)"\n',
}
"""What is installed: it asks Tarab for the script once in each shell, so an update brings the new one."""


def script(shell: str) -> str:
    """
    The completion script for `shell`.

    The parser is imported here, since the module `cli` imports this package.
    """
    from ..cli import build_parser

    parser = build_parser()
    attach_completers(parser)
    text = shtab.complete(parser, shell=shell, preamble="" if shell == "tcsh" else _preamble(shell))
    return text + FORMER_COMMAND.get(shell, "")


def _values(ctx: Context) -> int:
    if ctx.args.kind is None:
        raise UsageError(f"Name what is wanted: {', '.join(sorted(KINDS))}.")
    found = values(ctx, ctx.args.kind, ctx.args.words)
    ctx.out.emit(found, "\n".join(found))
    return 0


def run(ctx: Context) -> int:
    """Print or install the script, or print values for it."""
    shell = ctx.args.shell
    if shell == "values":
        return _values(ctx)
    if ctx.args.kind is not None:
        raise UsageError("KIND and WORD belong to `completion values`.")
    if not ctx.args.install:
        text = script(shell)
        ctx.out.emit_text({"shell": shell, "text": text}, text)
        return 0
    target = INSTALL_PATHS.get(shell)
    if target is None:
        raise UsageError(f"--install knows no place for {shell}. Without it the script is printed.")
    target = target.expanduser()
    if not ctx.dry_run:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(LOADERS[shell], encoding="utf-8")
    hint = "rm -f ~/.zcompdump* && exec zsh" if shell == "zsh" else "exec bash"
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
