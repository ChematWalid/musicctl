# Contributing

The [README](README.md) says how to install musicctl, [SPEC.md](SPEC.md) what it does exactly, and
[gui/README.md](gui/README.md) how the window is built.

## Rules

1. **One job per unit.** A function has at most 40 lines (without its docstring), a file at most 300 (without
   unit tests). Split by job, not into wrappers with one caller. No `utils` or `helpers` for everything.
2. **One direction of dependencies.** `commands` → `query` → `services`, `ops` and the others → `core`. In the
   window `app` → `screens` → `components`; `state` knows none of them. Components get data and return events.
3. **The window holds no rules about music or the player.** They live in musicctl, for every client. What
   works in the window works as a command too, and the other way round.
4. **No magic values.** Constants have names; colours and sizes are in `gui/src/theme.rs`. What can change
   from outside (addresses, limits, formats) is data or a setting.
5. **Strong, named types**, and no way around them.
6. **New kinds are entries** in a registry or table: a player, sink, source, stage or command is never another
   branch somewhere else.
7. **No silent errors.** Handle, log or raise.
8. **Names, not comments.** Code says itself what it does. Why it does so, a limit or a trap of a system is a name, a
   small function, the docstring of a function or constant, or the name of a test. Public functions have a docstring.
   Python has only the comments that tools read, such as `# type: ignore[...]` and `# noqa: ...`; Rust has docs
   (`///`, `//!`) and `// SAFETY:`. Scripts and plugins, which have no docs, say their whys in the header of the file.
9. **Tests come first where there is logic**, are named after what they show, and need no window, bus or
   network. A bug gets a test that fails without the fix.
10. **Reuse before you write, and delete before you add.** No options or layers for later. A known limit is
    marked `shortcut: <limit>, <when to upgrade>` in the docstring.

`tests/test_architecture.py` checks lengths, imports, comments, colours and sizes. Its exceptions each have a reason;
one that is not needed any more has to go.

## Before a pull request

```sh
uv sync --group dev
uv run ruff format . && uv run ruff check . && uv run mypy tarab musicctl && uv run pytest
cd gui && cargo fmt --check && cargo clippy --all-targets --locked -- -D warnings && cargo test --locked
```

Tests that need `mpv`, `ffmpeg` or `luajit` are skipped where those are missing. Commits have
[conventional](https://www.conventionalcommits.org) titles, such as `fix(player): keep the volume`. The
snapshots in `tests/golden/` change only on purpose.

## What runs on GitHub

A change starts only what is related to it; `AREAS` in `.github/related.py` says which file belongs to what. A file that
it does not know, such as a workflow, `pyproject.toml` or `packaging/`, starts everything. Jobs that are left out are
shown as skipped.

| Only | Runs |
|---|---|
| Documents (`.md`) | the Python tests that name a document |
| The GUI | its own tests, the real GUI on Linux and Windows, the installer, and the Python tests that name `gui/` |
| Python | everything but the tests of the GUI in Rust |

On Windows the Python tests are shared by three jobs, see `tests/parts.py`. A new test needs no entry anywhere.

**Everything, before a release.** The commit that gets the tag needs a complete run: a green one may have had
only a part of the jobs. The run is of the newest commit of the branch or tag that is named:

```sh
gh workflow run ci.yml --ref main
gh run list --workflow ci.yml --event workflow_dispatch --commit "$(git rev-parse origin/main)"
```

For an older commit, push a branch that ends there and name that one. The trial with a real app on Android stays apart:
`gh workflow run phone.yml`.

**Updates.** The jobs with the real GUI also build version 99.0.0 and let musicctl update itself to it: first with a
broken file, then with the right one. `packaging/releases.py` stands in for GitHub, and
`gui/click-through/update.json` names the buttons.
