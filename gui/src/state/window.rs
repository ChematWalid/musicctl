//! What the window remembers between two starts: where the user was, not settings of musicctl.
//!
//! To remember one more thing, add a field to [`WindowState`]. A part of the window that keeps its
//! choice itself also gets a line in `Gui::remember` and one in `Gui::new` (`src/app`).

use std::collections::BTreeMap;
use std::io;
use std::path::{Path, PathBuf};
use std::time::Duration;

use cpui::Ui;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::library::Source;
use super::news::VERSION;
use super::overview::Look;
use super::sidebar::SidebarState;
use super::sorting::Order;
use super::themes::Draft;
use crate::fonts::Fonts;
use crate::look::Look as Worn;
use crate::nav::Page;
use crate::platform::folders;
use crate::theme::size;

/// How long after a change it is saved: resizing makes many.
const DELAY: Duration = Duration::from_secs(1);
/// A file that cannot be read may be in use by another program for a moment: how often it is tried again, and
/// after how long.
const TRIES: usize = 10;
const PAUSE: Duration = Duration::from_millis(50);
/// Larger than any screen.
const LARGEST: f32 = 10_000.0;

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct WindowState {
    /// Width and height while it is not maximised.
    pub size: (f32, f32),
    pub maximised: bool,
    pub page: Page,
    /// What [`Page::Tracks`] shows.
    pub source: Source,
    /// The orders that the user chose, by `list_key` in `browse.rs`.
    pub orders: BTreeMap<String, Order>,
    /// How [`Page::Playlists`] shows them.
    pub playlists: Look,
    pub sidebar: SidebarState,
    /// When the failures in the log were last looked at, in seconds since 1970.
    pub failures_seen: f64,
    /// Whether the details of a song are open.
    pub details: bool,
    /// What happens to the music when the window closes; `None` asks.
    pub when_closed: Option<WhenClosed>,
    /// The user does without the guide for a new library.
    pub without_guide: bool,
    /// The page of the guide where the user left it; 0 when they did not.
    pub guide: usize,
    /// The player that this window started, while it plays: the next window takes it over.
    pub left_playing: Option<String>,
    /// What the GUI wears, so that the first frame has the right colours before musicctl answers.
    pub look: Worn,
    /// The fonts that the user chose. They are needed before musicctl can answer.
    pub fonts: Fonts,
    /// A theme that is made and not saved.
    pub theme_draft: Option<Draft>,
    /// The looks that were said to have colours which are hard to see.
    pub colours_told: Vec<String>,
    /// The newer version that was told of last, and when, in seconds since 1970.
    pub update_told: Option<(String, f64)>,
    /// The version that was here last.
    pub version: String,
    /// What a newer version wrote: it is still there when that one is back.
    #[serde(flatten)]
    pub other: Map<String, Value>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum WhenClosed {
    /// Stop the music.
    Stop,
    /// Keep playing.
    Keep,
}

impl Default for WindowState {
    fn default() -> Self {
        WindowState {
            size: size::WINDOW,
            maximised: false,
            page: Page::Home,
            source: Source::Library,
            orders: BTreeMap::new(),
            playlists: Look::default(),
            sidebar: SidebarState::default(),
            failures_seen: 0.0,
            details: false,
            when_closed: None,
            without_guide: false,
            guide: 0,
            left_playing: None,
            look: Worn::default(),
            fonts: Fonts::default(),
            theme_draft: None,
            colours_told: Vec::new(),
            update_told: None,
            version: String::new(),
            other: Map::new(),
        }
    }
}

/// The state with the file it is kept in.
#[derive(Default)]
pub struct Window {
    pub state: WindowState,
    /// Another version was here before.
    pub updated: bool,
    /// The user wants it to close whatever runs.
    pub closes: bool,
    /// The user wants it to close and to open again, whatever is lost.
    pub restarts: bool,
    /// `None` keeps nothing.
    path: Option<PathBuf>,
    /// The state when it was last looked at, and when to save what has changed since.
    seen: WindowState,
    due: Option<Duration>,
    /// Why it could not be saved, and whether that was told: once is enough.
    problem: Option<String>,
    told: bool,
}

impl Window {
    /// Reads the state from `path`. One that is missing or broken is as at the first start. So is one that
    /// cannot be read, but then nothing is saved: what the user chose is still in the file.
    pub fn load(path: Option<PathBuf>) -> Window {
        let Some(path) = path else { return Window::default() };
        match patiently(|| std::fs::read(&path), PAUSE) {
            Ok(text) => {
                let known = text.map(|text| read(&path, &text));
                let updated = known.as_ref().is_some_and(|state| state.version != VERSION);
                let state = known.unwrap_or_default();
                Window { seen: state.clone(), state, updated, path: Some(path), ..Window::default() }
            }
            Err(error) => {
                let what = "it is left as it is, and nothing is remembered this time";
                eprintln!("musicctl-gui: cannot read {}: {error}; {what}", path.display());
                Window::default()
            }
        }
    }

    /// Where it is kept, and what else belongs to the GUI.
    pub fn folder(&self) -> PathBuf {
        let folder = self.path.as_deref().and_then(Path::parent).map(Path::to_owned);
        folder.unwrap_or_else(|| std::env::temp_dir().join("musicctl-gui"))
    }

    /// Saves a change a moment after it was made. For every frame.
    pub fn keep(&mut self, ui: &mut Ui<'_>) {
        let now = ui.elapsed();
        if self.state != self.seen {
            self.seen = self.state.clone();
            self.due = Some(now + DELAY);
        }
        match self.due {
            Some(due) if due <= now => self.save(),
            Some(due) => ui.request_repaint_after(due - now),
            None => {}
        }
    }

    pub fn save(&mut self) {
        self.due = None;
        if let Some(path) = &self.path
            && let Err(error) = write(path, &self.state)
        {
            eprintln!("musicctl-gui: cannot save {}: {error}", path.display());
            self.problem = Some(format!(
                "The GUI cannot remember how you left it: {} cannot be written ({error}). \
                 Make sure that there is room and that you may write there.",
                path.display()
            ));
        }
    }

    /// Why the state could not be saved, once.
    pub fn take_problem(&mut self) -> Option<String> {
        let problem = self.problem.take()?;
        (!std::mem::replace(&mut self.told, true)).then_some(problem)
    }
}

/// `musicctl-gui/window.json` where programs keep their state.
pub fn default_path() -> Option<PathBuf> {
    Some(folders::state()?.join("musicctl-gui").join("window.json"))
}

/// What `read` gives, `None` if there is no such file. Tries again after each `pause`.
fn patiently(mut read: impl FnMut() -> io::Result<Vec<u8>>, pause: Duration) -> io::Result<Option<Vec<u8>>> {
    for _ in 0..TRIES {
        match read() {
            Ok(text) => return Ok(Some(text)),
            Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(None),
            Err(_) => std::thread::sleep(pause),
        }
    }
    read().map(Some)
}

/// The state in `text`, which `path` has.
///
/// It is read field by field: one that a newer version writes differently does not cost the others.
fn read(path: &Path, text: &[u8]) -> WindowState {
    let log = |what: &str| eprintln!("musicctl-gui: {}: {what}", path.display());
    let fields: Map<String, Value> = match serde_json::from_slice(text) {
        Ok(fields) => fields,
        Err(error) => {
            log(&format!("ignored, it is broken: {error}"));
            return WindowState::default();
        }
    };
    let mut state = WindowState::default();
    let mut good = Map::new();
    for (name, value) in fields {
        good.insert(name.clone(), value);
        match serde_json::from_value(Value::Object(good.clone())) {
            Ok(read) => state = read,
            Err(error) => {
                log(&format!("ignored {name}: {error}"));
                good.remove(&name);
            }
        }
    }
    let (width, height) = state.size;
    state.size = (width.clamp(size::WINDOW_MIN.0, LARGEST), height.clamp(size::WINDOW_MIN.1, LARGEST));
    state.sidebar.width = state.sidebar.width.clamp(size::SIDEBAR_MIN, size::SIDEBAR_MAX);
    state
}

/// The unfinished file is of this process: a second window writes its own.
fn write(path: &Path, state: &WindowState) -> io::Result<()> {
    if let Some(folder) = path.parent() {
        std::fs::create_dir_all(folder)?;
    }
    let new = path.with_extension(format!("{}.tmp", std::process::id()));
    let written = std::fs::write(&new, serde_json::to_vec_pretty(state)?);
    written.and_then(|()| std::fs::rename(&new, path)).inspect_err(|_| {
        let _ = std::fs::remove_file(&new);
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::look::Brightness;
    use crate::state::overview::View;
    use crate::state::playlist_order::PlaylistKey;
    use crate::state::sorting::SortKey;

    fn file(name: &str) -> PathBuf {
        let folder = std::env::temp_dir().join(format!("musicctl-gui-window-{}-{name}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        folder.join("window.json")
    }

    fn loaded(name: &str, text: &str) -> WindowState {
        let path = file(name);
        std::fs::write(&path, text).unwrap();
        let state = Window::load(Some(path.clone())).state;
        std::fs::remove_dir_all(path.parent().unwrap()).unwrap();
        state
    }

    #[test]
    fn it_is_read_as_it_was_written() {
        let path = file("round");
        let mut draft = Draft::default();
        (draft.base, draft.own) = ("Night".into(), true);
        let mut window = Window::load(Some(path.clone()));
        assert_eq!(window.state, WindowState::default());
        window.state = WindowState {
            size: (1000.0, 700.5),
            maximised: true,
            page: Page::Stats,
            source: Source::Playlist("Mix \"é\"".into()),
            orders: [("library".to_owned(), Order { key: SortKey::Plays, reversed: true })].into(),
            playlists: Look {
                view: View::Table,
                order: Order { key: PlaylistKey::LastPlayed, reversed: true },
            },
            sidebar: SidebarState {
                collapsed: true,
                width: 300.5,
                open: ["tools".to_owned()].into(),
                recent: vec!["ليل".into(), "Mix".into()],
            },
            failures_seen: 5.5,
            details: true,
            when_closed: Some(WhenClosed::Keep),
            without_guide: true,
            guide: 3,
            left_playing: Some("mpv".into()),
            look: Worn { theme: "Night".into(), brightness: Brightness::Dark, ..Worn::default() },
            fonts: Fonts { font: "Noto Sans".into(), ..Fonts::default() },
            theme_draft: Some(draft),
            colours_told: vec!["Night: text".into()],
            update_told: Some(("0.9.0".into(), 7.5)),
            version: "0.0.9".into(),
            other: Map::from_iter([("weather".to_owned(), Value::from(1))]),
        };
        let album = Source::Album { artist: "Juno".into(), album: "Harbour".into() };
        for source in [window.state.source.clone(), Source::Artist("Juno".into()), album] {
            window.state.source = source;
            window.save();
            assert_eq!(Window::load(Some(path.clone())).state, window.state);
        }
        let folder = path.parent().unwrap();
        assert_eq!(std::fs::read_dir(folder).unwrap().count(), 1, "nothing else is left there");
        std::fs::remove_dir_all(folder).unwrap();
    }

    #[test]
    fn what_is_broken_or_unknown_costs_nothing_else() {
        for text in ["", "{", "[1]", "null"] {
            assert_eq!(loaded("broken", text), WindowState::default(), "{text}");
        }
        let newer = r#"{"page": "Hologram", "weather": [1], "size": "big", "maximised": true}"#;
        let other = Map::from_iter([("weather".to_owned(), Value::from(vec![1]))]);
        assert_eq!(loaded("newer", newer), WindowState { maximised: true, other, ..WindowState::default() });
    }

    #[test]
    fn a_file_that_is_in_use_is_read_a_moment_later() {
        let mut busy = 3;
        let read = || match busy {
            0 => Ok(b"{}".to_vec()),
            _ => {
                busy -= 1;
                Err(io::Error::other("in use by another process"))
            }
        };
        assert_eq!(patiently(read, Duration::ZERO).unwrap(), Some(b"{}".to_vec()));
        let missing = || Err(io::ErrorKind::NotFound.into());
        assert_eq!(patiently(missing, Duration::ZERO).unwrap(), None);
        assert!(patiently(|| Err(io::Error::other("never")), Duration::ZERO).is_err());
    }

    /// A folder is no file to read, for any user. A file that is broken has nothing to lose.
    #[test]
    fn what_cannot_be_read_is_not_saved_over() {
        let path = file("unreadable");
        std::fs::create_dir(&path).unwrap();
        let mut window = Window::load(Some(path.clone()));
        assert_eq!((&window.state, &window.path), (&WindowState::default(), &None));
        window.state.maximised = true;
        window.save();
        let folder = path.parent().unwrap();
        assert_eq!(std::fs::read_dir(folder).unwrap().count(), 1, "nothing was written");
        std::fs::remove_dir_all(folder).unwrap();
        let path = file("broken-saved");
        std::fs::write(&path, "{").unwrap();
        assert_eq!(Window::load(Some(path.clone())).path, Some(path.clone()));
        std::fs::remove_dir_all(path.parent().unwrap()).unwrap();
    }

    #[test]
    fn an_impossible_size_is_limited() {
        assert_eq!(loaded("small", r#"{"size": [-5, 1]}"#).size, size::WINDOW_MIN);
        assert_eq!(loaded("wide", r#"{"sidebar": {"width": 9000}}"#).sidebar.width, size::SIDEBAR_MAX);
        assert_eq!(loaded("large", r#"{"size": [1e30, 800]}"#).size, (LARGEST, 800.0));
    }
}
