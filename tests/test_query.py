"""The filter language, pipelines, shell pipes, search, and recommendations by artist/genre/tag."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from mutagen.easyid3 import EasyID3

from tarab.app import open_app
from tarab.cli import expand_pipeline, main
from tarab.core.config import MusicConfig, load_config
from tarab.core.lock import library_lock
from tarab.core.merged import record_merged
from tarab.core.models import PlaylistEntry
from tarab.errors import TarabError, UsageError
from tarab.language import expr
from tarab.language.parser import parse
from tarab.language.syntax import Call, Or, Pipeline, Source, Term, Word
from tarab.query.stages import STAGES, Run, execute, stage
from tarab.query.text import parse_tracks
from tarab.search import Found, SearchIndex, match_expression
from tarab.services import recommend as rec_service
from tarab.smart.context import Candidate, EvalContext
from tarab.smart.engine import evaluate
from tarab.smart.rules import parse_rule
from tests.test_smart import NOW
from tests.test_smart import library as library


def program(text: str) -> tuple[Pipeline, ...]:
    return parse(Source(text), dict(STAGES.items()))


def call(name: str, *args: str, **kwargs: Any) -> Call:
    return Call(Word(name), tuple(map(Word, args)), **kwargs)


@pytest.fixture
def lib(library: MusicConfig, sandbox: Path) -> MusicConfig:
    """The tagged sandbox library with lyrics for two tracks and the fake history as default."""
    (library.tracks_dir / "Alpha - One.lrc").write_text("[00:01.00]Hello darkness\n[00:02.00]my old friend\n")
    (library.tracks_dir / "Beta - Two.lrc").write_text("[00:01.00]يا حبيبي تعال\n", encoding="utf-8")
    config = sandbox / "config.toml"
    config.write_text(config.read_text() + '\n[history]\nsource = "fakehist"\n')
    return load_config(config)


def titles(cfg: MusicConfig, text: str) -> list[str]:
    run = Run(open_app(cfg), refresh=False)
    run.ctx.now = NOW
    return [t.title for t in execute(text, run)]


@pytest.mark.parametrize(
    ("where", "expected"),
    [
        ("genre:rock", {"One", "Three"}),
        ("GENRE=rock year>2010", {"Three"}),
        ("genre:rock OR artist:beta", {"One", "Two", "Three"}),
        ("genre:rock AND NOT (year<2010 OR title:four)", {"Three"}),
        ("NOT genre:rock NOT genre:hip", {"Four"}),
        ("plays>=2", {"One"}),
        ("plays:0", {"Three", "Four"}),
        ("last_played<2", {"One"}),
        ("added>30", {"One", "Two"}),
        ("playlist:liked", {"One", "Two"}),
        ('title~"^t(wo|hree)$"', {"Two", "Three"}),
        ("has_lyrics:yes", {"One", "Two"}),
        ("has_lyrics:no", {"Three", "Four"}),
        ('lyrics:"old friend"', {"One"}),
        ("has_cover:yes", set()),
        ("alpha", {"One"}),
        ("script:latin", {"One", "Two", "Three", "Four"}),
        ("script:arabic", set()),
        ("", {"One", "Two", "Three", "Four"}),
    ],
)
def test_filter_expressions(lib: MusicConfig, where: str, expected: set[str]) -> None:
    assert set(titles(lib, f"library | where {where}")) == expected


@pytest.mark.parametrize(
    ("genre", "where"),
    [('7" mix', "genre='7\" mix'"), ("7\" 'x'", r'genre~"^(?-i:7\x22 \x27x\x27)\Z"')],
)
def test_a_genre_with_quotes_is_found_as_the_gui_asks(lib: MusicConfig, genre: str, where: str) -> None:
    song = EasyID3(lib.tracks_dir / "Alpha - One.mp3")
    song["genre"] = genre
    song.save()
    assert titles(lib, f"library | where {where} | limit 5") == ["One"]


@pytest.mark.parametrize(
    "bad",
    ["genre:", "(genre:rock", "genre:rock)", "AND x", "x OR", "nope:1", "year:abc", "year~2", "title<3",
     "has_lyrics:maybe", 'title~"("', "NOT"],
)  # fmt: skip
def test_invalid_filters_are_usage_errors(bad: str) -> None:
    with pytest.raises(UsageError):
        expr.parse(bad)


def test_script_detection() -> None:
    assert expr.scripts("فيروز - نسم علينا") == "arabic"
    assert expr.scripts("Fairuz - نسم 2") == "arabic latin"
    assert expr.scripts("123 - !") == ""


def test_smart_rules_share_the_filter_language(lib: MusicConfig) -> None:
    ctx = EvalContext(lib, open_app(lib).store, now=NOW)
    rule = parse_rule("R", {"genre": "rock", "where": "has_lyrics:yes OR plays>9", "sort": "title"})
    assert [c.title for c in evaluate(rule, ctx)] == ["One"]
    with pytest.raises(UsageError, match=r"'R'.*nope"):
        parse_rule("R", {"where": "nope:1"})


def test_pipeline_syntax() -> None:
    [tree] = program("""list "My | Mix" 'b(c' | where (a:1 OR b~"x|y") | add into Liked""")
    either = Or((Term(Word("a"), ":", Word("1")), Term(Word("b"), "~", Word("x|y"))))
    assert tree.calls == (
        call("list", "My | Mix", "b(c"),
        call("where", filter=either, text='(a:1 OR b~"x|y")'),
        call("add", "into", "Liked"),
    )
    [nested] = program("add Liked (list X | where (a:1) | limit 2)")[0].calls
    assert nested.args == (Word("Liked"),)
    assert (nested.input,) == program("list X | where (a:1) | limit 2")


@pytest.mark.parametrize(
    "bad", ["", "list |", "| list", "add X (list", "list X)", "add X (list Y) Z", 'list "x']
)
def test_bad_pipeline_syntax(bad: str) -> None:
    with pytest.raises(UsageError):
        program(bad)


@pytest.mark.parametrize(
    "bad", ["limit 2", "list Liked | list Liked", "list | limit x", "list | bogus", "list Nope"]
)
def test_misused_stages_are_reported(lib: MusicConfig, bad: str) -> None:
    with pytest.raises(TarabError):
        titles(lib, bad)


def test_mistakes_are_found_before_anything_changes(lib: MusicConfig) -> None:
    for bad in ("list Liked | add Mix | bogus", "list Liked | add Mix | where nope:1"):
        with pytest.raises(UsageError):
            titles(lib, bad)
    assert not open_app(lib).store.exists("Mix")


def test_sort_limit_random(lib: MusicConfig) -> None:
    assert titles(lib, "library | sort plays | limit 2") == ["One", "Two"]
    assert titles(lib, "library | sort year --reverse | limit 1") == ["Three"]
    assert len(titles(lib, "library | random 3")) == 3
    assert titles(lib, "history --limit 1") == ["Two"]


def files(cfg: MusicConfig, playlist: str) -> list[str]:
    return [e.filename.removesuffix(".mp3") for e in open_app(cfg).store.load(playlist)]


def test_pipeline_and_nested_form_change_playlists(
    lib: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cli = ["-c", str(sandbox / "config.toml")]
    assert main([*cli, "library | where genre:rock | sort title | add Rock Mix2 --at start"]) == 0
    assert files(lib, "Rock") == files(lib, "Mix2") == ["Alpha - One", "Gamma - Three"]
    assert main([*cli, "add into Liked (list Rock | where title:three)"]) == 0
    assert files(lib, "Liked") == ["Gamma - Three", "Alpha - One", "Beta - Two"]
    assert main([*cli, "-n", "list Rock | remove from Liked"]) == 0
    assert len(files(lib, "Liked")) == 3
    assert main([*cli, "list Rock | remove from Liked | add Other"]) == 0
    assert files(lib, "Liked") == ["Beta - Two"]
    assert files(lib, "Other") == ["Alpha - One", "Gamma - Three"]
    out = sandbox / "out.csv"
    assert main([*cli, f"list Other | export {out}"]) == 0
    assert "Gamma" in out.read_text()
    assert main([*cli, "library | where artist:nobody | add Empty"]) == 1
    assert not open_app(lib).store.exists("Empty")
    capsys.readouterr()
    assert main([*cli, "--json", "list Other | limit 1"]) == 0
    assert json.loads(capsys.readouterr().out)["data"]["tracks"][0]["file"] == "Alpha - One.mp3"


@pytest.mark.parametrize("producer", [["list", "Liked"], ["--json", "list", "Liked"], ["search", "one"],
                                      ["list", "--where", "title:one"], ["history"], ["--json", "history"]])  # fmt: skip
def test_any_track_listing_can_be_piped_into_add(
    lib: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
    producer: list[str],
) -> None:  # fmt: skip
    cli = ["-c", str(sandbox / "config.toml")]
    assert main([*cli, *producer]) == 0
    monkeypatch.setattr("sys.stdin", io.StringIO(capsys.readouterr().out))
    assert main([*cli, "add", "-p", "Piped"]) == 0
    assert "Alpha - One" in files(lib, "Piped")
    assert set(files(lib, "Piped")) <= {"Alpha - One", "Beta - Two"}


def test_remove_reads_stdin(lib: MusicConfig, sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cli = ["-c", str(sandbox / "config.toml")]
    monkeypatch.setattr("sys.stdin", io.StringIO("   1. Alpha - One [pinned]\n"))
    assert main([*cli, "remove", "-p", "Liked"]) == 0
    assert files(lib, "Liked") == ["Beta - Two"]
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert main([*cli, "remove", "-p", "Liked"]) == 2
    assert files(lib, "Liked") == ["Beta - Two"]


def test_stdin_rejects_paths_and_lines_that_are_not_tracks(cfg: MusicConfig) -> None:
    store = open_app(cfg).store
    envelope = json.dumps({"data": [{"label": "X - Y", "file": "../../secret.mp3", "url": ""}]})
    assert [t.filename for t in parse_tracks(store, envelope)] == [""]
    assert parse_tracks(store, "Liked: 200 tracks\n") == []


def test_expand_pipeline() -> None:
    assert expand_pipeline(["list Liked | add X", "--json"]) == ["query", "list Liked | add X", "--json"]
    assert expand_pipeline(["-c", "/my dir/c.toml", "list", "My Mix"]) == [
        "-c",
        "/my dir/c.toml",
        "list",
        "My Mix",
    ]
    assert expand_pipeline(["-n", "a | b"]) == ["-n", "query", "a | b"]


def test_a_stage_plugs_in_without_touching_the_parser(
    lib: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(STAGES, "_items", dict(STAGES._items))

    @stage("last", "filter", "The last track")
    def last(args: Any, tracks: list[Candidate], run: Run) -> list[Candidate]:
        return tracks[-1:]

    assert titles(lib, "list Liked | last") == ["Two"]


def test_search_ranks_updates_and_forgets(lib: MusicConfig) -> None:
    ctx = EvalContext(lib, open_app(lib).store)
    index = SearchIndex(lib.state_dir)
    index.update(lib.tracks_dir, ctx.tags)
    assert index.find("darkness hel") == Found([], ["Alpha - One.mp3"])
    assert index.find("alpha hel") == Found([], ["Alpha - One.mp3"])
    assert index.find("alpha") == Found(["Alpha - One.mp3"], [])
    assert index.find("حبيبي").sung == ["Beta - Two.mp3"]
    nothing = Found([], [])
    assert index.find('"old my"') == index.find('"') == index.find("()*:^") == nothing
    (lib.tracks_dir / "Alpha - One.lrc").write_text("[00:01.00]Something new\n")
    (lib.tracks_dir / "Beta - Two.mp3").unlink()
    index.update(lib.tracks_dir, EvalContext(lib, open_app(lib).store).tags)
    assert index.find("darkness") == index.find("حبيبي") == nothing
    assert index.find("something").sung == ["Alpha - One.mp3"]


def test_match_expression_cannot_inject_fts_syntax() -> None:
    assert match_expression('a "b c" NEAR(x') == '"a" "b c" "near x"*'


def test_show(lib: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["-c", str(sandbox / "config.toml"), "show", "alpha"]) == 0
    out = capsys.readouterr().out
    assert "Rock" in out and "Liked" in out and "Hello darkness" in out


def test_show_json_has_lyric_times(
    lib: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def timed() -> list[dict[str, Any]]:
        assert main(["-c", str(sandbox / "config.toml"), "--json", "show", "alpha"]) == 0
        lines: list[dict[str, Any]] = json.loads(capsys.readouterr().out)["data"]["timed"]
        return lines

    (lib.tracks_dir / "Alpha - One.lrc").write_text("[00:01.50]Hello old friend\n[00:04.00]Again\n")
    assert timed()[0] == {"start": 1.5, "end": 4.0, "text": "Hello old friend", "words": []}
    (lib.tracks_dir / "Alpha - One.words.lrc").write_text("[00:01.50]<00:01.50>Hello <00:02.25>friend\n")
    assert timed()[0]["words"] == [{"start": 1.5, "text": "Hello "}, {"start": 2.25, "text": "friend"}]


@pytest.fixture
def radio(monkeypatch: pytest.MonkeyPatch) -> list[list[dict[str, str]]]:
    """Replaces the YouTube Music helper; records the seeds it was asked for."""
    asked: list[list[dict[str, str]]] = []

    def helper(script: Path, payload: str, what: str) -> list[dict[str, str]]:
        asked.append(json.loads(payload))
        names = [("Alpha", "One"), ("New", "Song"), ("Newer", "Tune")]
        return [
            {"artist": a, "title": t, "video_id": "v", "url": "https://youtu.be/abcdefghijk", "seed": "s"}
            for a, t in names
        ]

    monkeypatch.setattr(rec_service, "run_json_helper", helper)
    return asked


def test_recommend_by_artist_genre_and_tag(
    lib: MusicConfig, sandbox: Path, radio: list[list[dict[str, str]]], capsys: pytest.CaptureFixture[str]
) -> None:
    """Only printing must not wait for the lock: `recommend | add` holds it."""
    cli = ["-c", str(sandbox / "config.toml")]
    with library_lock(lib.state_dir):
        assert (
            main(
                [
                    *cli,
                    "--lock-timeout",
                    "0",
                    "recommend",
                    "--artist",
                    "A",
                    "--genre",
                    "g",
                    "--tag",
                    "late night",
                ]
            )
            == 0
        )
    assert radio[0] == [
        {"kind": "artist", "text": "A"},
        {"kind": "theme", "text": "g"},
        {"kind": "theme", "text": "late night"},
    ]
    assert "New - Song" in (out := capsys.readouterr().out) and "Alpha - One" not in out
    assert [t.label for t in parse_tracks(open_app(lib).store, out)] == ["New - Song", "Newer - Tune"]
    assert main([*cli, "recommend", "--genre", "g", "--include-known", "--size", "1", "-p", "Recs"]) == 0
    assert files(lib, "Recs") == ["Alpha - One"]
    assert main([*cli, "recommend", "--genre", "g", "--from", "Liked", "--size", "1"]) == 0
    assert {s["kind"] for s in radio[-1]} == {"theme", "song"}


def test_recommend_reports_when_every_download_failed(
    lib: MusicConfig, sandbox: Path, radio: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("offline")

    monkeypatch.setattr("tarab.ops.tracks.resolve_and_download", fail)
    assert main(["-c", str(sandbox / "config.toml"), "recommend", "--genre", "g", "-p", "Recs"]) == 1


def test_label_lookup_uses_playlist_labels(cfg: MusicConfig) -> None:
    store = open_app(cfg).store
    store.save("P", [PlaylistEntry(1, "Fancy Name", "../Tracks/Alpha - One.mp3")])
    assert [t.filename for t in parse_tracks(store, "1. Fancy Name\n")] == ["Alpha - One.mp3"]


def test_sidecar_files_are_never_taken_for_the_track(cfg: MusicConfig) -> None:
    (cfg.tracks_dir / "Only Lyrics - Here.lrc").write_text("[00:01.00]la\n")
    assert [t.filename for t in parse_tracks(open_app(cfg).store, "Only Lyrics - Here\n")] == [""]


def test_the_stages_have_one_order_whatever_is_imported_first() -> None:
    code = "import tarab.query.actions; from tarab.query.stages import STAGES; print(*STAGES.names())"
    names = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert names.split()[:1] + names.split()[-1:] == ["list", "export"]
    assert names.index("where") < names.index("duplicates") < names.index("add")


def test_files_are_taken_in_the_order_given(lib: MusicConfig, sandbox: Path) -> None:
    """Also one that is there twice, and one under the name that it had before it was merged."""
    assert titles(lib, 'files "Gamma - Three.mp3" "Alpha - One.mp3" "Gamma - Three.mp3"') == [
        "Three",
        "One",
        "Three",
    ]
    record_merged(lib.state_dir, {"Old - Name.mp3": "Beta - Two.mp3"})
    assert titles(lib, 'files "Old - Name.mp3" "Alpha - One.mp3"') == ["Two", "One"]
    with pytest.raises(UsageError, match=r"does not have gone\.mp3"):
        titles(lib, 'files "Alpha - One.mp3" gone.mp3')
    line = ["-c", str(sandbox / "config.toml"), "query", "--"]
    assert main([*line, 'files -- "Gamma - Three.mp3" "Alpha - One.mp3" | add -- New']) == 0
    assert files(lib, "New") == ["Gamma - Three", "Alpha - One"]
