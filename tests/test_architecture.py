"""
The rules of CONTRIBUTING.md that a machine can check, for `musicctl/` and `gui/src/`; comments also elsewhere.

A rule is a plain function from the sources (path -> text) to the places that break it. `EXCEPTIONS` is
the only way around one, and must lose an entry as soon as it is not needed any more.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

type Sources = dict[str, str]
type Rule = Callable[[Sources], set[str]]

ROOT = Path(__file__).parent.parent
MAX_FILE = 300
MAX_FUNCTION = 40


ENTRY_POINTS = ("__main__", "cli", "entrypoints", "plugins", "server")
LEVELS = {
    **{"platform": -1, "errors": -1, "actions": -1, "core": 0, "registry": 0},
    **{"query": 2, "commands": 3, **dict.fromkeys(ENTRY_POINTS, 4)},
}
"""Modules import from their own level and those below; what is not named is at 1, like `services` and `ops`."""


def _level(module: str) -> int:
    return LEVELS.get(module, 1)


def _imports(path: str, text: str) -> Iterator[tuple[str, str]]:
    """`(module, name)` for all that a file imports from musicctl; the module without `musicctl.`."""
    package = path.split("/")[:-1]
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            yield from ((a.name.removeprefix("musicctl."), "") for a in node.names if "musicctl." in a.name)
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            module = [*base, *(node.module or "").split(".")]
            if module[0] == "musicctl":
                inside = ".".join(filter(None, module[1:]))
                yield from ((inside or alias.name, alias.name) for alias in node.names)


def python_imports_upwards(sources: Sources) -> set[str]:
    """`commands` -> `query` -> `services`, `ops` and the others -> `core`, never the other way."""
    found = set()
    for path, text in _python(sources):
        own = path.removeprefix("musicctl/").removesuffix(".py").split("/")[0]
        for module, _name in _imports(path, text):
            target = module.split(".")[0]
            if _level(target) > _level(own):
                found.add(f"{path} -> {target}")
    return found


PHONE = "musicctl/phone/"
OUT_OF_REACH = {"server", "commands", "query", "cli", "entrypoints", "plugins"}


def the_phone_reaches_no_command(sources: Sources) -> set[str]:
    """`musicctl/phone/` is what others in a network can reach: it knows nothing that runs a command."""
    return {
        f"{path} -> {module}"
        for path, text in _python(sources)
        if path.startswith(PHONE)
        for module, _name in _imports(path, text)
        if module.split(".")[0] in OUT_OF_REACH
    }


def python_imports_private(sources: Sources) -> set[str]:
    """What begins with `_` belongs to its module, also among plugins and commands."""
    return {
        f"{path} -> {module}.{name}"
        for path, text in _python(sources)
        for module, name in _imports(path, text)
        if name.startswith("_") and not name.startswith("__") and module != name
    }


SYSTEM_MODULES = {"fcntl", "msvcrt", "ctypes", "_winapi", "winreg", "winrt"}
SYSTEM_NAMES = {"sys.platform", "os.name"}
SYSTEM_WORDS = re.compile(r"/proc\b|/bin/sh|\b(?:systemctl|busctl|xdg-open|schtasks)\b")


def python_asks_the_system(sources: Sources) -> set[str]:
    """Only `musicctl/platform/` knows the operating system; callers never ask which one it is."""
    return {
        f"{path} -> {found}"
        for path, text in _python(sources)
        if not path.startswith("musicctl/platform/")
        for found in _system_parts(ast.parse(text))
    }


def _system_parts(tree: ast.AST) -> Iterator[str]:
    """What belongs to one system: modules, questions which one it is, and texts that are no docstring."""
    texts = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names if a.name.split(".")[0] in SYSTEM_MODULES)
        elif isinstance(node, ast.ImportFrom) and not node.level:
            if (node.module or "").split(".")[0] in SYSTEM_MODULES:
                yield node.module or ""
        elif isinstance(node, ast.Attribute) and ast.unparse(node) in SYSTEM_NAMES:
            yield ast.unparse(node)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in texts:
            yield from SYSTEM_WORDS.findall(node.value)


TEXT_METHODS = {"read_text": 0, "write_text": 1}
STARTS = {"run", "Popen", "check_output"}


def python_looks_for_programs(sources: Sources) -> set[str]:
    """Only `platform.programs.find_program` does: it also finds what was installed after musicctl started."""
    return {
        path
        for path, text in _python(sources)
        if path != "musicctl/platform/programs.py"
        and re.search(r"\bshutil\.which\b|\bfrom shutil import .*\bwhich\b", text)
    }


def python_text_without_encoding(sources: Sources) -> set[str]:
    """Every file and program is read and written in UTF-8, which is not what Windows does by itself."""
    return {
        f"{path}:{node.lineno}"
        for path, text in _python(sources)
        for node in ast.walk(ast.parse(text))
        if isinstance(node, ast.Call) and _guesses_the_encoding(node)
    }


def python_starts_by_name(sources: Sources) -> set[str]:
    """Windows looks for a bare name in the current folder first: `find_program` has the full path."""
    start = re.compile(r"(?:\b(?:run|Popen|run_process)\(\s*|\bcmd\s*=\s*)\[\s*[\"']")
    outside = ((p, text) for p, text in _python(sources) if not p.startswith("musicctl/platform/posix/"))
    return {path for path, text in outside if start.search(text)}


def what_ends_the_isolation(sources: Sources) -> set[str]:
    """The `undo` of `monkeypatch` also takes back what fixtures have set; `with monkeypatch.context()` ends its own only."""
    return {
        p
        for p, text in sources.items()
        if p.startswith("tests/") and re.search(r"\bmonkeypatch\.undo\(", text)
    }


def _guesses_the_encoding(call: ast.Call) -> bool:
    options = {k.arg: ast.unparse(k.value) for k in call.keywords}
    name = call.func.attr if isinstance(call.func, ast.Attribute) else ast.unparse(call.func)
    if "encoding" in options:
        return False
    if name in TEXT_METHODS:
        return len(call.args) <= TEXT_METHODS[name]
    if name in STARTS:
        return "text" in options
    modes = [a.value for a in call.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
    of_path = isinstance(call.func, ast.Attribute) and (not call.args or modes[:1] != [])
    is_file = name == "open" and (isinstance(call.func, ast.Name) or of_path)
    return is_file and not any("b" in m for m in [options.get("mode", ""), *modes[-1:]])


def python_reads_directly(sources: Sources) -> set[str]:
    """
    Files are read with `platform.reading` or `platform.files.read_bytes`.

    They wait for one that is just replaced, and one that cannot be read is no empty one.
    """
    return {
        path
        for path, text in _python(sources)
        if path.split("/")[1] not in ("platform", "helpers")
        and any(isinstance(node, ast.Call) and _reads(node) for node in ast.walk(ast.parse(text)))
    }


def _reads(call: ast.Call) -> bool:
    name = ast.unparse(call.func)
    if name == "tomllib.load":
        return True
    method = isinstance(call.func, ast.Attribute) and call.func.attr
    if method in ("read_text", "read_bytes"):
        return True
    if method != "open" and name != "open":
        return False
    arguments = call.args if method else call.args[1:]
    if not arguments:
        return not any(k.arg == "mode" for k in call.keywords)
    mode = arguments[0]
    return isinstance(mode, ast.Constant) and str(mode.value).startswith("r") and "+" not in str(mode.value)


def the_systems_differ(sources: Sources) -> set[str]:
    """What `platform/JOB.py` offers has the same arguments in `posix/JOB.py` and `windows/JOB.py`."""
    sides: dict[str, dict[str, set[str]]] = {"posix": {}, "windows": {}}
    for path, text in _python(sources):
        parts = path.split("/")
        if len(parts) == 4 and parts[1] == "platform" and parts[3] != "__init__.py":
            sides[parts[2]][parts[3]] = set(_offered(ast.parse(text)))
    posix, windows = sides["posix"], sides["windows"]
    return {
        f"{job}: {name}"
        for job in posix.keys() | windows.keys()
        for name in posix.get(job, set()) ^ windows.get(job, set())
        if re.split(r"\W", name)[0] in sources.get(f"musicctl/platform/{job}", name)
    }


def _offered(tree: ast.AST, owner: str = "") -> Iterator[str]:
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
            yield f"{owner}{node.name}({ast.unparse(node.args)}) -> {node.returns and ast.unparse(node.returns)}"
        elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            yield from _offered(node, f"{node.name}.")


def _python(sources: Sources) -> Iterator[tuple[str, str]]:
    """The files of musicctl itself; the tests and scripts only have to follow `python_comments`."""
    return ((p, text) for p, text in sources.items() if p.startswith("musicctl/") and p.endswith(".py"))


_TOOL = r"# (type: ignore(\[[\w, -]+\])?|noqa(: [A-Z]+\d+(, ?[A-Z]+\d+)*)?|pragma: no cover|(fmt|isort): \w+)"
FOR_TOOLS = re.compile(rf"#!.*|# -\*-.*|{_TOOL}(\s+{_TOOL})*")
"""Comments that a tool reads, without any prose behind them."""


def python_comments(sources: Sources) -> set[str]:
    """Names, docstrings and test names say it, not comments; only what a tool reads is one."""
    return {
        f"{path}: {token.string}"
        for path, text in sources.items()
        if path.endswith(".py")
        for token in tokenize.generate_tokens(io.StringIO(text).readline)
        if token.type == tokenize.COMMENT and not FOR_TOOLS.fullmatch(token.string)
    }


def _python_functions(text: str) -> Iterator[tuple[str, int]]:
    """Names and lengths, without the docstrings."""
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            assert node.end_lineno is not None
            first = node.body[0]
            doc = 0
            if ast.get_docstring(node, clean=False) is not None and first.end_lineno is not None:
                doc = first.end_lineno - first.lineno + 1
            yield node.name, node.end_lineno - node.lineno + 1 - doc


FORBIDDEN = {
    "components": r"crate::(?:app|screens)\b|state::shared\b|state::client::(?:Client\b|\{[^}]*\bClient\b)",
    "screens": r"crate::app\b",
    "state": r"crate::(?:app|screens|components)\b",
}
"""What the files of a folder do not name: `app` -> `screens` -> `components`; `state` knows none of them."""

SIZED = (
    r"w|h|size|min_w|min_h|max_w|max_h|p|px|py|pt|pb|pl|pr|gap|text_size|line_height|top|left|right|bottom"
    r"|rounded|row_height"
)
PIXELS = re.compile(rf"\.(?:{SIZED})\((?:[^()]*,)?\s*-?(?!0(?:\.0)?\s*[,)])\d+(?:\.\d+)?\s*[,)]")
COLOUR = re.compile(r"\bColor::(?:hex|rgba?|hsla?|new)\(|\b0x[0-9a-fA-F]{6}\b")
FUNCTION = re.compile(r"^(\s*)(?:pub(?:\([^)]*\))? )?(?:const )?fn (\w+)")


def rust_imports_upwards(sources: Sources) -> set[str]:
    """See `FORBIDDEN`."""
    found = set()
    for path, text in _rust(sources):
        folder = path.removeprefix("gui/src/").split("/")[0]
        if folder in FORBIDDEN:
            found |= {f"{path} -> {match}" for match in re.findall(FORBIDDEN[folder], text)}
    return found


def rust_colours(sources: Sources) -> set[str]:
    """Colours have names, in `theme.rs`."""
    return {path for path, text in _rust(sources) if path != "gui/src/theme.rs" and COLOUR.search(text)}


def rust_pixels(sources: Sources) -> set[str]:
    """Sizes and distances have names, in `theme.rs`; 0 and parts of another size need none."""
    return {path for path, text in _rust(sources) if path != "gui/src/theme.rs" and PIXELS.search(text)}


MESSAGES = "gui/src/state/message.rs"


def rust_toasts(sources: Sources) -> set[str]:
    """Only `state/message.rs` shows messages: it has the window drawn until they are in their place."""
    return {path for path, text in _rust(sources) if path != MESSAGES and ".toast(" in text}


PLATFORM = "gui/src/platform/"
SYSTEM = re.compile(
    r"\bcfg(?:_attr)?!?\([^\]\n]*(?<!\")\b(?:windows|unix|target_os|target_family)\b|\bstd::os::|\bCommand::new\("
)


def rust_system(sources: Sources) -> set[str]:
    """Only `platform/` knows the operating system and starts programs, also in tests."""
    return {
        path
        for path, text in sources.items()
        if path.startswith("gui/src/") and not path.startswith(PLATFORM) and SYSTEM.search(_uncommented(text))
    }


COVER = re.compile(r"(?<![\w.])(?:cover|cover_with|mosaic)\((?!s\b)")
COVERS = ("gui/src/components/cover.rs", "gui/src/components/play_cover.rs")


def rust_covers(sources: Sources) -> set[str]:
    """A cover plays or opens what it is of: `cover_button` draws it."""
    found = set()
    for path, text in _rust(sources):
        if path in COVERS:
            continue
        name = ""
        for line in text.split("\n"):
            if match := FUNCTION.match(line):
                name = match[2]
            elif COVER.search(line):
                found.add(f"{path}: {name}")
    return found


PLAYLIST_FIELD = "gui/src/components/playlist_field.rs"


def rust_comboboxes(sources: Sources) -> set[str]:
    """`playlist_field.rs` has the fields for playlists: one of its own forgets the new or the deleted ones."""
    return {path for path, text in _rust(sources) if path != PLAYLIST_FIELD and "combobox(" in text}


def _rust(sources: Sources) -> Iterator[tuple[str, str]]:
    """The files of the GUI with comments emptied, and without unit tests, which are at the end."""
    for path, text in sources.items():
        if path.startswith("gui/src/") and path.endswith(".rs") and not re.search(r"/tests(?:/|\.rs$)", path):
            yield path, _uncommented(re.split(r"^#\[cfg\(test\)\]\nmod tests \{", text, flags=re.M)[0])


def _uncommented(text: str) -> str:
    return re.sub(r"^[ \t]*//.*$", "", text, flags=re.M)


RUST_TOKEN = re.compile(
    r"""(?P<doc>///(?!/)[^\n]*|//![^\n]*)|(?P<comment>//[^\n]*|/\*.*?\*/)"""
    r"""|b?c?r(?P<hashes>\#*)".*?"(?P=hashes)|"(?:\\.|[^"\\])*"|'(?:\\[^\n]+?|[^'\\\n])'""",
    re.S,
)
"""What `//` can be in: a doc, a comment, or a string (raw, or with escapes) or a character."""


def rust_comments(sources: Sources) -> set[str]:
    """Names and docs say it, not comments; only `// SAFETY:` is one, for who reads unsafe code."""
    return {
        f"{path}: {match['comment']}"
        for path, text in sources.items()
        if path.endswith(".rs")
        for match in RUST_TOKEN.finditer(text)
        if match["comment"] and not match["comment"].startswith("// SAFETY:")
    }


def _rust_functions(text: str) -> Iterator[tuple[str, int]]:
    """
    Names and lengths. As rustfmt leaves it, a function ends at the first `}` below its `fn`.

    One that is only declared, or on one line, has no body.
    """
    lines = text.split("\n")
    for start, line in enumerate(lines):
        if not (match := FUNCTION.match(line)):
            continue
        for end in range(start, len(lines)):
            if lines[end] == f"{match[1]}}}":
                yield match[2], end - start + 1
                break
            if lines[end].endswith((";", "}")) and lines[end].startswith((f"{match[1]}fn", f"{match[1]})")):
                break


def long_files(sources: Sources) -> set[str]:
    """At most `MAX_FILE` lines, without the unit tests."""
    files = [*_python(sources), *_rust(sources)]
    return {path for path, text in files if len(text.splitlines()) > MAX_FILE}


def long_functions(sources: Sources) -> set[str]:
    """At most `MAX_FUNCTION` lines, without the docstring."""
    found = [(path, _python_functions(text)) for path, text in _python(sources)]
    found += [(path, _rust_functions(text)) for path, text in _rust(sources)]
    return {
        f"{path}: {name}" for path, functions in found for name, lines in functions if lines > MAX_FUNCTION
    }


RULES: tuple[Rule, ...] = (
    long_files,
    long_functions,
    python_imports_upwards,
    the_phone_reaches_no_command,
    python_imports_private,
    python_asks_the_system,
    python_looks_for_programs,
    python_starts_by_name,
    python_text_without_encoding,
    what_ends_the_isolation,
    python_reads_directly,
    python_comments,
    the_systems_differ,
    rust_comments,
    rust_imports_upwards,
    rust_colours,
    rust_pixels,
    rust_toasts,
    rust_system,
    rust_covers,
    rust_comboboxes,
)

EXCEPTIONS: dict[Rule, dict[str, str]] = {
    long_files: {
        "gui/src/theme.rs": "one long table of names",
    },
    python_reads_directly: {
        "musicctl/core/copying.py": "songs, in parts; nobody replaces them meanwhile",
        "musicctl/lyrics/wasm/build.py": "it builds the module, for developers",
    },
    python_starts_by_name: {
        "musicctl/lyrics/wasm/build.py": "it builds the module, for developers",
    },
    what_ends_the_isolation: {
        "tests/test_isolation.py": "it shows that the isolation stays",
    },
    python_imports_upwards: {
        "musicctl/commands/completion.py -> cli": "it completes the whole parser; imported when it runs",
        "musicctl/commands/plugins.py -> plugins": "it lists what was loaded",
        "musicctl/commands/serve.py -> server": "it starts the server; imported when it runs",
        "musicctl/core/store.py -> formats": "playlists are kept as M3U",
        "musicctl/query/checker.py -> commands": "only a type, not imported when it runs",
    },
    rust_comboboxes: {
        "gui/src/components/setting_field.rs": "the values of a setting",
        "gui/src/components/smart_rule_form.rs": "genres and artists",
    },
    rust_covers: {
        "gui/src/app/dragging.rs: label": "it moves with the pointer",
        "gui/src/components/activity.rs: picture": "the playlist or song is gone",
        "gui/src/components/collection_header.rs: show": "its page is this one; its buttons are beside it",
        "gui/src/components/player_bar/track.rs: track": "all of it is a button",
        "gui/src/components/playlist_card.rs: picture": "all of the card is a button",
        "gui/src/components/playlist_table.rs: name": "it draws its play button itself, for the row under the pointer",
        "gui/src/components/queue_list/mod.rs: song": "it draws its play button itself, for the row under the pointer",
        "gui/src/components/resume_row.rs: cover": "the list has no page",
        "gui/src/components/search_results.rs: row": "all of the row is a link",
        "gui/src/components/sidebar/playlist_row.rs: cover": "all of the row is a link",
        "gui/src/components/smart_rule_card.rs: picture": "the playlist is not built yet",
        "gui/src/components/song_card.rs: picture": "all of the card is a button",
        "gui/src/components/song_line.rs: show": "the song is not in the library",
        "gui/src/components/stats.rs: first_cover": "the song is not in the library",
        "gui/src/components/stats.rs: row": "nothing can be played",
        "gui/src/components/suggestion_row.rs: because_of": "the song is not in the library",
        "gui/src/components/suggestion_row.rs: names": "it plays or loads already",
        "gui/src/components/track_stage.rs: cover": "neither the album nor the list has a page",
        "gui/src/components/track_stage.rs: next": "all of the line is a button",
        "gui/src/components/track_table.rs: song": "it draws its play button itself, for the row under the pointer",
    },
}
"""What may break a rule, and why."""


PYTHON = ("musicctl", "tests", "gui/click-through", "packaging", ".github")
"""Where there is Python; other folders have what is built or installed."""


def the_sources() -> Sources:
    python = [file for folder in PYTHON for file in ROOT.glob(f"{folder}/**/*.py")]
    files = [*python, *ROOT.glob("gui/src/**/*.rs"), ROOT / "gui/build.rs"]
    return {file.relative_to(ROOT).as_posix(): file.read_text(encoding="utf-8") for file in files}


@pytest.mark.parametrize("rule", RULES, ids=lambda rule: rule.__name__)
def test_the_code_follows(rule: Rule) -> None:
    """In here an exception that nobody needs any more is as wrong as a missing one."""
    broken, excepted = rule(the_sources()), EXCEPTIONS.get(rule, {}).keys()
    assert not broken - excepted, rule.__doc__
    assert not excepted - broken, "These exceptions are not needed any more: remove them"


def test_an_exception_that_is_not_needed_is_noticed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(EXCEPTIONS, rust_colours, {"gui/src/gone.rs": "it was needed once"})
    with pytest.raises(AssertionError, match="remove them"):
        test_the_code_follows(rust_colours)


RUST_CLIENT = "use crate::state::client::{Client, State};"


def python_function(lines: int, doc: str = "") -> str:
    return f"def f():\n{doc}" + "    x = 1\n" * (lines - 1)


def rust_function(lines: int) -> str:
    return (
        "impl A {\n    pub fn f(\n        a: u8,\n    ) -> u8 {\n"
        + "        a;\n" * (lines - 4)
        + "    }\n}\n"
    )


@pytest.mark.parametrize(
    ("rule", "path", "good", "bad"),
    [
        (long_files, "musicctl/a.py", "x = 1\n" * 300, "x = 1\n" * 301),
        (long_files, "gui/src/a.rs", "//\n" * 300 + "#[cfg(test)]\nmod tests {\n}\n", "//\n" * 301),
        (
            long_functions,
            "musicctl/a.py",
            python_function(40, '    """A.\n\n    B."""\n'),
            python_function(41),
        ),
        (long_functions, "gui/src/a.rs", rust_function(40), rust_function(41)),
        (
            python_imports_upwards,
            "musicctl/query/a.py",
            "from ..services.b import c",
            "from ..commands import c",
        ),
        (
            the_phone_reaches_no_command,
            "musicctl/phone/a.py",
            "from ..ops import likes",
            "from ..server import rpc",
        ),
        (the_phone_reaches_no_command, "musicctl/phone/a.py", "from .. import app", "from .. import cli"),
        (python_imports_upwards, "musicctl/core/a.py", "from .b import c", "from ..services.b import c"),
        (
            python_imports_upwards,
            "musicctl/services/b/a.py",
            "from ...core import c",
            "from ...query import c",
        ),
        (python_imports_upwards, "musicctl/ops/a.py", "import json", "import musicctl.cli"),
        (python_imports_upwards, "musicctl/ops/a.py", "from .. import services", "from .. import commands"),
        (python_imports_private, "musicctl/sinks/a.py", "from . import b as _b", "from .b import _c"),
        (python_imports_upwards, "musicctl/platform/a.py", "from ..errors import c", "from ..core import c"),
        (python_asks_the_system, "musicctl/core/a.py", "import socket", "import fcntl"),
        (python_asks_the_system, "musicctl/core/a.py", '"""Asks busctl."""', 'x = ["busctl", "list"]'),
        (what_ends_the_isolation, "tests/a.py", "with monkeypatch.context():", "monkeypatch" + ".undo()"),
        (python_starts_by_name, "musicctl/a.py", "run([find_bin('fzf'), x])", "run(['fzf', x])"),
        (python_looks_for_programs, "musicctl/a.py", "shutil.move(a, b)", "shutil.which('mpv')"),
        (python_looks_for_programs, "musicctl/a.py", "x = 'which'", "from shutil import move, which"),
        (python_asks_the_system, "musicctl/core/a.py", "x = os.environ", "x = sys.platform == 'linux'"),
        (python_text_without_encoding, "musicctl/a.py", 'a.open("rb")', 'a.open("w")'),
        (
            python_text_without_encoding,
            "musicctl/a.py",
            'a.write_text(b, encoding="utf-8")',
            "a.write_text(b)",
        ),
        (python_text_without_encoding, "musicctl/a.py", "run(a, capture_output=True)", "run(a, text=True)"),
        (python_reads_directly, "musicctl/a.py", "read_text(a)", "a.read_text()"),
        (python_reads_directly, "musicctl/a.py", 'open(a, "xb")', "open(a)"),
        (python_reads_directly, "musicctl/a.py", 'a.open("a")', 'a.open("rb")'),
        (python_comments, "tests/a.py", 'x = "# a"  # noqa: BLE001', "x = 1  # noqa: BLE001 - it may fail"),
        (python_comments, "musicctl/a.py", "x = y  # type: ignore[a-b]  # noqa: F401", "# why\nx = 1"),
        (python_comments, "packaging/a.py", '#!/usr/bin/env python3\n"""# A."""', "x = 1  # isort of"),
        (the_systems_differ, "musicctl/platform/posix/a.py", "def _f(): ...", "def f(): ..."),
        (rust_comments, "gui/src/a.rs", 'let a = "http://b"; // SAFETY: c', 'let a = "http://b"; // c'),
        (rust_comments, "gui/src/tests/a.rs", "//! A.\n/// B.\nfn a() {}", "//// B.\nfn a() {}"),
        (
            rust_comments,
            "gui/build.rs",
            'let a = (r#"" // "#, b\'"\', \'\\\'\', "\\" // ");',
            "let a = '\"'; /* b */",
        ),
        (rust_comments, "gui/src/a.rs", "fn a<'b>(c: &'b str) {}", "fn a<'b>(c: &'b str) {} // 'd'"),
        (rust_imports_upwards, "gui/src/components/a.rs", "use crate::theme::size;", "use crate::app::Page;"),
        (rust_imports_upwards, "gui/src/components/a.rs", "use crate::state::client::State;", RUST_CLIENT),
        (rust_imports_upwards, "gui/src/screens/a.rs", "use crate::components::b;", "use crate::app::Page;"),
        (rust_imports_upwards, "gui/src/state/a.rs", "// crate::app\n", "use crate::components::b;"),
        (rust_colours, "gui/src/a.rs", "t.accent.alpha(0.5)", "Color::hex(0x101010)"),
        (rust_pixels, "gui/src/a.rs", "ui.row().gap(space::WIDE / 2.0).top(0).px(0.0)", "ui.row().gap(12)"),
        (rust_toasts, "gui/src/a.rs", "message(ui, done).success();", "ui.toast(done).success();"),
        (rust_system, "gui/src/a.rs", "#[cfg(test)]", "#[cfg(all(test, windows))]"),
        (rust_system, "gui/src/tests/a.rs", "command(program)", "std::process::Command::new(program)"),
        (rust_comboboxes, "gui/src/a.rs", "ui.select(&mut a, &b);", "ui.multi_combobox(&mut a, &b);"),
        (rust_covers, "gui/src/a.rs", "cover_button(ui, of);", "cover(ui, art, of, side);"),
        (rust_pixels, "gui/src/a.rs", "text.line_height(size * 1.15)", "ui.column().size(size::HIT, 24.0)"),
    ],
)
def test_a_rule_notices_what_breaks_it(rule: Rule, path: str, good: str, bad: str) -> None:
    assert rule({path: good}) == set()
    assert len(rule({path: bad})) == 1


def test_names_and_sizes_of_the_theme_are_at_home_there() -> None:
    source = "pub const INK: Color = Color::hex(0x101010);\nui.row().gap(12);"
    assert rust_colours({"gui/src/theme.rs": source}) == rust_pixels({"gui/src/theme.rs": source}) == set()
