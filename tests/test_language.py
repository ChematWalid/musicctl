"""The musicctl language: clauses, statements, field options, checks before running, carets, `--explain`."""

from __future__ import annotations

import json
import random
import re
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

import pytest

from musicctl.app import open_app
from musicctl.cli import expand_pipeline, main
from musicctl.commands import COMMANDS, CommandSpec
from musicctl.commands.base import commands_by_name
from musicctl.core.config import MusicConfig
from musicctl.core.lock import library_lock
from musicctl.errors import UnknownNameError, UsageError
from musicctl.language import expr
from musicctl.language.parser import parse, parse_filter
from musicctl.language.syntax import And, Filter, Not, Or, Source, Term, Text, Word
from musicctl.query.base import clauses
from musicctl.query.checker import CommandPlan, PipelinePlan, check
from musicctl.query.stages import STAGES, Run, execute, stage
from musicctl.server import Service
from musicctl.smart.context import Candidate
from tests.conftest import on_linux
from tests.test_query import files, titles
from tests.test_query import lib as lib
from tests.test_smart import library as library

type Cli = Callable[..., int]


@pytest.fixture
def cli(lib: MusicConfig, sandbox: Path) -> Cli:
    """Runs musicctl on the tagged library (Liked: Alpha - One, Beta - Two)."""
    return lambda *args: main(["-c", str(sandbox / "config.toml"), *args])


def program(text: str) -> list[list[tuple[str, list[str] | Filter | None]]]:
    """Statements as `(name, words or filter)` per stage."""
    trees = parse(Source(text), dict(STAGES.items()))
    return [
        [
            (c.name.text, c.filter if STAGES.get(c.name.text).takes_filter else [w.text for w in c.args])
            for c in tree.calls
        ]
        for tree in trees
    ]


def test_clauses_are_the_stages_they_stand_for(cli: Cli, lib: MusicConfig) -> None:
    """It orders as `sort plays` does: most first. Clauses work from left to right."""
    clause = "from library where genre:rock order by year desc limit 1"
    assert program(clause) == program("from library | where genre:rock | sort year desc | limit 1")
    assert titles(lib, clause) == ["Three"]
    assert titles(lib, "library ORDER  BY plays asc LIMIT 2 | limit 1") != ["One"]
    assert titles(lib, "library order by plays limit 1") == ["One"]
    assert program("from library where genre:rock sort by title") == program(
        "from library where genre:rock order by title"
    )
    assert titles(lib, "from Liked limit 1 order by title") == ["One"]
    assert titles(lib, "history where title:one") == ["One"]


def test_a_clause_of_two_words_is_also_a_stage(lib: MusicConfig) -> None:
    for words in ("sort by", "order by", "ORDER  by"):
        expected = program("from library | sort title | limit 1")
        assert program(f"from library | {words} title | limit 1") == expected
    assert program('library | "sort" by') == [[("library", []), ("sort", ["by"])]]
    assert titles(lib, "from library | sort by title | limit 1") == ["Four"]


def test_quoted_words_are_never_keywords() -> None:
    assert program("""from "where" 'limit' ord"er" by limit 2""") == [
        [("from", ["where", "limit", "order", "by"]), ("limit", ["2"])]
    ]
    assert program('from A where "limit" limit 2') == [
        [("from", ["A"]), ("where", Text(Word("limit"))), ("limit", ["2"])]
    ]
    grouped = Or((Text(Word("limit")), Text(Word("order"))))
    assert program("from A where (limit OR order) limit 2")[0][1:] == [("where", grouped), ("limit", ["2"])]


def test_a_playlist_called_library_is_reachable(cli: Cli, lib: MusicConfig) -> None:
    assert cli("from Liked limit 1 | add library") == 0
    assert len(titles(lib, "from library")) == 4
    assert titles(lib, 'from "library"') == titles(lib, "list library") == ["One"]


def test_old_stages_do_not_get_keywords() -> None:
    assert program("list where limit 5") == [[("list", ["where", "limit", "5"])]]
    assert program("search love order by title") == [[("search", ["love", "order", "by", "title"])]]
    words = And((Term(Word("artist"), ":", Word("a")), Text(Word("limit")), Text(Word("1"))))
    assert program("library | where artist:a limit 1") == [[("library", []), ("where", words)]]


@pytest.mark.parametrize("bad", ["from Liked where", "from Liked where limit 2", "from"])
def test_bad_clauses(lib: MusicConfig, bad: str) -> None:
    with pytest.raises(UsageError):
        titles(lib, bad)


def test_mistyped_clause_is_suggested(lib: MusicConfig) -> None:
    with pytest.raises(UsageError, match="no playlist 'limt', did you mean 'limit'"):
        titles(lib, "from library limt 3")


def test_plugin_stages_can_have_clauses_filters_and_raw_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(STAGES, "_items", dict(STAGES._items))

    @stage("top", "source", "x", takes_clauses=True)
    @stage("unless", "filter", "x", None, takes_filter=True, clauses=("but not",))
    @stage("say", "action", "x", None)
    def anything(args: Any, tracks: list[Candidate], run: Run) -> list[Candidate]:
        return tracks

    [plan] = check(Source("""top but not artist:a limit 3 | say "a b" (c | d; e) 'x|y' | limit 1"""))
    assert isinstance(plan, PipelinePlan)
    assert [s.name for s in plan.steps] == ["top", "unless", "limit", "say", "limit"]
    assert plan.steps[1].filter == Term(Word("artist"), ":", Word("a"))
    assert plan.steps[3].args.text == """"a b" (c | d; e) 'x|y'"""
    stage("other", "filter", "x", None, takes_filter=True, clauses=("but not",))(anything)
    with pytest.raises(ValueError, match="Duplicate clause"):
        clauses()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("list Steins;Gate a;b", [("list", ["Steins;Gate", "a;b"])]),
        pytest.param(
            r"list \| a\ b \; 'it''s'", [("list", ["|", "a b", ";", "its"])],
            marks=on_linux("a folder may end with a backslash on Windows"),
        ),
        (r'list "a\"b" "a\x" a"b c"d', [("list", ['a"b', r"a\x", "ab cd"])]),
        ("list a\u00a0b \u00a0| limit 2", [("list", ["a\u00a0b"]), ("limit", ["2"])]),
        (r"where title~a\|b", [("where", Term(Word("title"), "~", Word(r"a\|b")))]),
        ("where (title~a|b)", [("where", Term(Word("title"), "~", Word("a|b")))]),
        ("where ", [("where", None)]),
        (r'where file~"^(?-i:It\x22s|b)\Z" | limit 1',
         [("where", Term(Word("file"), "~", Word(r"^(?-i:It\x22s|b)\Z"))), ("limit", ["1"])]),
    ],
)  # fmt: skip
def test_words_and_filters_read_as_before(text: str, expected: list[Any]) -> None:
    assert program(text) == [expected]


def test_a_filter_outside_a_pipeline_has_no_separators() -> None:
    assert parse_filter(Source("title~a|b x;")) == And(
        (Term(Word("title"), "~", Word("a|b")), Text(Word("x;")))
    )


def test_statements_run_in_order_and_stop_at_the_first_failure(
    cli: Cli,
    lib: MusicConfig,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli("library | where genre:rock | add Rock ; from Rock limit 1 | add First; dedupe Rock ;") == 0
    assert files(lib, "First") == ["Alpha - One"]
    capsys.readouterr()
    assert cli("--json", "dedupe Rock ; library | where artist:nobody | add No ; library | add Never") == 1
    out = json.loads(capsys.readouterr().out)
    assert [(s["statement"], s["exit_code"]) for s in out["data"]["statements"]] == [
        ("dedupe Rock", 0),
        ("library | where artist:nobody | add No", 1),
    ]
    assert out["data"]["statements"][0]["data"]["Rock"]["removed"] == 0
    assert (out["ok"], out["error"]["exit_code"]) == (False, 1)
    assert any("1 statement not run" in w for w in out["meta"]["warnings"])
    assert cli("--json", "dedupe Rock ; list Nope ; library | add Never") == 2
    out = json.loads(capsys.readouterr().out)
    assert len(out["data"]["statements"]) == 1 and "Nope" in out["error"]["message"]
    assert not open_app(lib).store.exists("Never")


@pytest.mark.parametrize(
    "mistake",
    [
        "library | limit foo", "library | bogus", "snyc spotify", "library | where nope:1", "library --plays x",
        "list --where nope:1", "list --names --plays x", "query 'library | bogus'", "dedupe", "dedupe Liked --nope",
        "library | sort titel", "library | add X --at nowhere", "library | export x.foo", "remote nope x",
        "library | play --player nope", "limit 2", "list | library", "list | add X (list)", "list Liked | dedupe",
        "player volume 500", "playlist drop Liked x", "playlist rename A", "library | where (a", 'list "a',
    ],
)  # fmt: skip
def test_a_mistake_anywhere_is_found_before_anything_runs(cli: Cli, lib: MusicConfig, mistake: str) -> None:
    assert cli(f"library | add New ; dedupe Liked ; {mistake}") == 2
    assert not open_app(lib).store.exists("New")
    assert cli(f"{mistake} ; library | add New") == 2
    assert not open_app(lib).store.exists("New")


def test_every_command_is_a_statement() -> None:
    """It may need arguments; it must not be an unknown name."""
    for name, spec in commands_by_name().items():
        interactive = [] if "*" in spec.interactive else [False]
        for user_present in (True, *interactive):
            try:
                [_first, plan] = check(Source(f"plugins ; {name}"), commands_by_name(), user_present)
            except UsageError as exc:
                assert not isinstance(exc, UnknownNameError), name
                continue
            assert isinstance(plan, PipelinePlan) or plan.spec is spec


def test_a_call_alone_is_the_command_where_the_stage_makes_no_sense() -> None:
    def kind(text: str) -> str:
        [plan] = check(Source(text), commands_by_name())
        return plan.spec.name if isinstance(plan, CommandPlan) else "pipeline"

    assert kind("list Liked") == kind("recommend --genre rap") == kind("history -l 3") == "pipeline"
    assert kind("list --names") == kind("ls Liked") == "list"
    assert kind("add 'A - B' -p Liked") == "add"
    assert kind("recommend --daily") == "recommend"
    with pytest.raises(UsageError, match=r"'add' needs songs.*As a command.*--playlist"):
        check(Source("add Liked"), commands_by_name())


def test_a_new_command_works_without_changes_here(
    cli: Cli, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(COMMANDS, "_items", dict(COMMANDS._items))
    seen = []

    def run(ctx: Any) -> int:
        seen.append(
            (ctx.args.action, ctx.args.speed, ctx.dry_run, ctx.args.no_refresh, ctx.args.lock_timeout)
        )
        ctx.out.emit({"a": ctx.args.action}, "ran")
        return 0

    def configure(p: Any) -> None:
        p.add_argument("action", choices=["spin", "wait"])
        p.add_argument("--speed", type=int, default=1)

    COMMANDS.register("disc", CommandSpec("disc", "x", configure, run, interactive=("wait",)))
    assert cli("-n", "--lock-timeout", "3", "query", "--no-refresh", "disc spin --speed 2 ; disc spin") == 0
    assert seen == [("spin", 2, True, True, 3.0), ("spin", 1, True, True, 3.0)]
    with pytest.raises(UsageError, match="needs a terminal"):
        check(Source("disc spin ; disc wait"), commands_by_name(), interactive=False)


def test_statements_take_and_release_the_library_lock(cli: Cli, lib: MusicConfig) -> None:
    text = "library | add A ; merge A -p B ; query 'from B | add C' ; undo C"
    with library_lock(lib.state_dir):
        assert cli("--lock-timeout", "0", text) == 3
        assert cli("--lock-timeout", "0", "-n", "library | add A ; dedupe Liked") == 0
    assert not open_app(lib).store.exists("A")
    assert cli("--lock-timeout", "0", text) == 0
    assert len(files(lib, "B")) == 4 and not open_app(lib).store.exists("C")


def test_serve_refuses_interactive_statements_before_anything_runs(lib: MusicConfig, sandbox: Path) -> None:
    service = Service(sandbox / "config.toml")
    for last in (
        "play Liked",
        "lyrics live",
        "watch",
        "browse",
        "library | play",
        "query 'library | play'",
        "serve",
    ):
        answer = service.query(f"library | add Copy ; {last}")
        assert "needs a terminal" in answer["error"]["message"], last
        assert answer["error"]["exit_code"] == 2
    assert not open_app(lib).store.exists("Copy")
    for fine in ("library | play --background", "play Liked --background"):
        check(Source(fine), commands_by_name(), interactive=False)
    answer = service.query("from Liked limit 1 | add Copy ; list --names ; dedupe Copy", refresh=False)
    assert answer["ok"] and len(answer["data"]["statements"]) == 3


def test_fields_are_options_of_sources_and_of_list(
    cli: Cli,
    lib: MusicConfig,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert titles(lib, "library --genre rock --plays 0") == ["Three"]
    assert titles(lib, "list Liked --has-lyrics=yes --artist beta | limit 5") == ["Two"]
    assert titles(lib, "from library --year 2020 where genre:nothing") == []
    assert cli("list Liked --genre rock | remove Liked") == 0
    assert files(lib, "Liked") == ["Beta - Two"]
    capsys.readouterr()
    assert cli("--json", "list", "--genre", "rock", "--where", "plays:0") == 0
    assert [t["title"] for t in json.loads(capsys.readouterr().out)["data"]] == ["Three"]
    assert cli("list", "--plays", "many") == 2


def test_options_of_the_stage_win_also_when_abbreviated(
    lib: MusicConfig,
    cli: Cli,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`--l` is `--limit`, not `--lyrics`, and `--d` is `--dry-run`, not `--duration`."""
    [plan] = check(Source("recommend --genre rap --a X --title live"))
    assert isinstance(plan, PipelinePlan)
    [step] = plan.steps
    assert (step.args.genre, step.args.artist) == (["rap"], ["X"])
    assert step.filter == Term(Word("title"), ":", Word("live"))
    assert len(titles(lib, "history --l 1")) == 1
    assert cli("list", "--d") == 0
    monkeypatch.setattr(expr.FIELDS, "_items", dict(expr.FIELDS._items))
    expr.FIELDS.register("short_title", expr.Field("flag", lambda c, ctx: len(c.title) < 4, "x"))
    assert titles(lib, "library --short-title yes") == titles(lib, "library | where short_title:yes") != []


def test_words_split_by_the_shell(cli: Cli, lib: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    """The `-n` of the last one makes all of it a dry run."""
    assert cli("library | add 'My | Mix' where") == 0
    capsys.readouterr()

    def found(*words: str) -> list[str]:
        assert cli("--json", *words) == 0
        return [t["title"] for t in json.loads(capsys.readouterr().out)["data"]["tracks"]]

    assert found("from", "My | Mix", "where", "genre:rock", "order", "by", "title", "limit", "1") == ["One"]
    assert found("from", "My | Mix", "where", "(title~one|three", "OR", "x)", "limit", "5") == [
        "One",
        "Three",
    ]
    assert found("library", "where", "genre:rock AND NOT title:one", "|", "limit", "5") == ["Three"]
    assert found("library", "--genre", "rock", "where", "title:one|x OR title:three") == ["Three"]
    assert cli("from", "Liked", "|", "add", "A B", ";", "from", "A B", "|", "add", "C", "-n") == 2
    assert cli("from", "Liked", "|", "add", "A B", ";", "from", "A B", "|", "add", "C") == 0
    assert files(lib, "C") == files(lib, "Liked")
    assert cli("from", "") == 2


def test_only_lines_that_were_errors_become_programs() -> None:
    for line in (
        ["search", "a", "|", "b"],
        ["add", "x", "-p", "A", ";"],
        ["list", "from"],
        ["bogus", "x"],
        ["-n"],
    ):
        assert expand_pipeline(line) == line
    assert expand_pipeline(["-n", "from", "A B", "--json", "--genre", "x", "--config=c", "--lock-timeout", "1"]) == [
        "-n", "query", "--words", "--json", "--config=c", "--lock-timeout", "1", "--", "from", "A B", "--genre", "x",
    ]  # fmt: skip
    assert expand_pipeline(["remote", "ytmusic", "--", "-n"])[-3:] == ["ytmusic", "--", "-n"]


def shown(text: str, words: bool = False) -> tuple[str, str]:
    """The text that the caret points at, and the message."""
    with pytest.raises(UsageError) as caught:
        check(Source.of_words(text.split()) if words else Source(text), commands_by_name())
    message, line, caret = str(caught.value).split("\n")
    start = len(caret) - len(caret.lstrip())
    columns = [ch for ch in line if ch not in "\u064e\u0651" for _ in range(2 if ch in "日本" else 1)]
    return "".join(columns[start : len(caret)]), message


@pytest.mark.parametrize(
    ("text", "at", "message"),
    [
        ("library | wher a:1", "wher", "did you mean 'where'?"),
        ("library | where gnre:rap", "gnre", "did you mean 'genre'?"),
        ("library | sort titel", "titel", "did you mean 'title'?"),
        ("library | add X --forse", "--forse", "did you mean '--force'?"),
        ("library | limit 2 ; snyc", "snyc", "did you mean 'sync'?"),
        ("list فيروز | where title:نسم AND genr:عربي", "genr", "did you mean 'genre'?"),
        ("list فَيّروز | limit خمسة", "خمسة", "invalid int"),
        ("list 日本 | where plays:日本", "日日本本", "needs a number"),
        ("library | where (a OR b", "", "Expected ')' but found the end"),
        ("library | where a)", ")", "Unexpected ')'"),
        ("library\t| where year>x", "x", "needs a number"),
        ("library --plays many", "many", "needs a number"),
        ("library | where title>3", ">", "is text"),
        ("library | limit 3 | sync", "sync", "separate it with ';'"),
        ('list "My Mix | limit 2', '"My Mix | limit 2', 'Missing closing "'),
    ],
)
def test_errors_point_at_the_mistake(text: str, at: str, message: str) -> None:
    found, told = shown(text)
    assert found == at and message in told
    if '"' not in text and "\t" not in text:
        assert shown(text, words=True)[0] == at


def test_long_and_multi_line_texts_show_only_the_place() -> None:
    long = " ".join(["word"] * 5000)
    with pytest.raises(UsageError) as caught:
        check(Source(f"library\n| where {long}\n nope:1 {long}\n| limit 2"))
    _message, line, caret = str(caught.value).split("\n")
    assert line.startswith("   nope:1 word") and line.endswith("…") and len(line) < 200
    assert caret.strip() == "^^^^" and line[caret.index("^") :].startswith("nope")
    with pytest.raises(UsageError) as caught:
        check(Source(f"library | where {long} nope:1 {long}"))
    _message, line, caret = str(caught.value).split("\n")
    assert line[2] == "…" and line[caret.index("^") :].startswith("nope:1")


def test_explain_shows_the_checked_program_and_runs_nothing(
    cli: Cli,
    lib: MusicConfig,
    capsys: pytest.CaptureFixture[str],
) -> None:
    text = "sync spotify ; add into New (list Liked --genre pop | where NOT (year<2000 OR x))"
    assert cli("query", "--explain", text) == 0
    assert capsys.readouterr().out.splitlines() == [
        "1. command sync sources=['spotify']",
        "2. pipeline",
        "   source list playlists=['Liked']",
        "     genre : 'pop'",
        "   filter where",
        "     not",
        "       or",
        "         year < '2000'",
        "         word 'x'",
        "   action add playlists=['into', 'New'] at='end'",
    ]
    assert cli("--json", "query", "--explain", text) == 0
    sync, pipeline = json.loads(capsys.readouterr().out)["data"]["statements"]
    assert (sync["command"], sync["mutates"]) == ("sync", True)
    source, where, add = pipeline["stages"]
    assert source["filter"] == {"field": "genre", "op": ":", "value": "pop"}
    assert where["filter"] == {"not": {"or": [{"field": "year", "op": "<", "value": "2000"}, {"word": "x"}]}}
    assert (add["stage"], add["kind"], add["args"]["force"]) == ("add", "action", False)
    assert not open_app(lib).store.exists("New")
    assert cli("query", "--explain", "library | bogus") == 2


REPO = Path(__file__).parent.parent


@pytest.mark.parametrize("name", ["docs/GUIDE.md", "README.md", "musicctl/cli.py"])
def test_documented_programs_are_valid(name: str) -> None:
    """`one-per-artist` is the stage of the example plugin."""
    text = (REPO / name).read_text(encoding="utf-8")
    programs = re.findall(r'^ *musicctl (?:query --explain )?"([^"\n]+ [^"\n]*)"', text, re.MULTILINE)
    assert programs
    for found in programs:
        if "one-per-artist" not in found:
            check(Source(found), commands_by_name())


def test_the_examples_of_the_gui_are_valid() -> None:
    """They are read where the GUI has them."""
    text = (REPO / "gui/src/screens/query/examples.rs").read_text(encoding="utf-8")
    found = re.search(r"const EXAMPLES: \[Example; (\d+)\] = \[(.*?)\n\];", text, re.DOTALL)
    assert found
    programs = [json.loads(it) for it in re.findall(r'\btext: ("(?:[^"\\]|\\.)*")', found[2])]
    assert len(programs) == int(found[1])
    for program in programs:
        check(Source(program), commands_by_name())


def random_filter(rng: random.Random, depth: int = 0) -> Filter:
    values = [
        "rap",
        "a b",
        "AND",
        "limit",
        "Don't",
        "x|y",
        "a;",
        "(z)",
        "نسم علينا",
        "",
        "^(a|b)$",
        "\\",
        "a:b",
    ]
    kind = rng.randrange(5 if depth < 4 else 2)
    if kind == 0:
        return Text(Word(rng.choice(values)))
    if kind == 1:
        return Term(
            Word(rng.choice(["artist", "title"])), rng.choice([":", "=", "!=", "~"]), Word(rng.choice(values))
        )
    if kind == 2:
        return Not(random_filter(rng, depth + 1))
    return rng.choice([And, Or])(tuple(random_filter(rng, depth + 1) for _ in range(rng.randint(2, 3))))


def written(node: Filter) -> str:
    """`node` in the language, every group in parentheses."""
    if isinstance(node, Text):
        return f'"{node.word.text}"'
    if isinstance(node, Term):
        return f'{node.field.text}{node.op}"{node.value.text}"'
    if isinstance(node, Not):
        return f"NOT ({written(node.part)})"
    return (" AND " if isinstance(node, And) else " OR ").join(f"({written(p)})" for p in node.parts)


def test_written_trees_read_back_the_same() -> None:
    rng = random.Random(89)
    for _ in range(400):
        tree = random_filter(rng)
        text = written(tree)
        assert parse_filter(Source(text)) == tree
        assert program(f"from A where {text} limit 1 | where {text} ; library") == [
            [("from", ["A"]), ("where", tree), ("limit", ["1"]), ("where", tree)],
            [("library", [])],
        ]


PIECES = [*"|;()'\"\\:=<>~ \t\n-", " ", " ", "; ", " | ", "list", "from", "library", "where", "limit", "order by",
          "sort", "add", "sync", "query", "genre:", "title~", "plays>", "--genre", "--", "--at", "AND", "OR", "NOT", "x",
          "5", "'a b'", '"a b"', "Don't", "فيروز", "\u0651", "日", "\u00a0", "\x00", "\ud800", "a{99999999999}", "1:2"]  # fmt: skip


def test_no_text_can_cause_anything_but_a_usage_error() -> None:
    rng = random.Random(31)
    accepted = 0
    for _ in range(6000):
        pieces = rng.choices(PIECES, k=rng.randint(1, 12))
        joined = rng.choice(["", " "]).join(pieces)
        for source in (Source(joined), Source(f"library | where {joined}"), Source.of_words(pieces)):
            try:
                check(source, commands_by_name())
                accepted += 1
            except UsageError as exc:
                assert str(exc).count("\n") in (0, 2)
        with suppress(UsageError):
            expr.parse(joined)
    assert accepted > 500


@pytest.mark.parametrize(
    "text",
    [
        "(" * 5000, "NOT " * 5000 + "x", "a~" + "(" * 5000, 'title~"' + "(" * 5000 + '"',
        "duration:" + "9" * 400 + ":00", "duration:" + "9" * 5000 + ":00", 'title~"a{99999999999999}"',
    ],
)  # fmt: skip
def test_extreme_filters_are_usage_errors(text: str) -> None:
    with pytest.raises(UsageError):
        expr.parse(text)
    with pytest.raises(UsageError):
        check(Source("add X (" * 5000 + text))
    assert expr.parse("(" * 90 + "a" + ")" * 90)


def test_execute_takes_one_pipeline(lib: MusicConfig) -> None:
    with pytest.raises(UsageError, match="one pipeline"):
        execute("library ; library", Run(open_app(lib)))
