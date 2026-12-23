//! What was played and what is in the library, as `musicctl stats` and `history` count it.

use cpui::Ui;
use serde::Deserialize;
use serde_json::Value;

use super::collections::Album;
use super::loaded::Loaded;
use super::shared::Shared;
use crate::args;

#[derive(Default)]
pub struct Statistics {
    pub overview: Loaded<Overview>,
    /// The most played first.
    pub albums: Loaded<Vec<Album>>,
    pub sections: Loaded<Sections>,
    pub history: Loaded<History>,
}

#[derive(Default, Deserialize)]
#[serde(default)]
pub struct Overview {
    pub unique_tracks: usize,
    pub total_mib: f64,
    pub total_plays: usize,
    pub playlists: Vec<Value>,
    pub top_tracks: Vec<TopTrack>,
    pub top_artists: Vec<TopArtist>,
}

#[derive(Deserialize)]
pub struct TopTrack {
    pub track: String,
    pub plays: usize,
    /// `None` for a song that is not in the library.
    #[serde(default)]
    pub file: Option<String>,
}

#[derive(Deserialize)]
pub struct TopArtist {
    pub artist: String,
    pub plays: usize,
}

#[derive(Default, Deserialize)]
#[serde(default)]
pub struct Sections {
    pub streaks: Streaks,
    pub trends: Vec<Month>,
    pub forgotten: Vec<Forgotten>,
    pub genres: Vec<Group>,
    pub decades: Vec<Group>,
    pub coverage: serde_json::Map<String, Value>,
}

#[derive(Default, Deserialize)]
#[serde(default)]
pub struct Streaks {
    pub active_days: usize,
    pub current: usize,
    pub longest: usize,
    pub longest_from: Option<String>,
    pub longest_to: Option<String>,
}

#[derive(Deserialize)]
pub struct Month {
    /// `2026-01`
    pub month: String,
    pub plays: usize,
    pub top_artist: String,
}

#[derive(Deserialize)]
pub struct Forgotten {
    pub label: String,
    pub file: String,
    pub plays: usize,
    pub last_played: String,
}

#[derive(Deserialize)]
pub struct Group {
    #[serde(alias = "genre", alias = "decade")]
    pub name: String,
    pub tracks: usize,
    pub plays: usize,
}

#[derive(Default, Deserialize)]
pub struct History {
    pub plays: Vec<Play>,
}

#[derive(Deserialize)]
pub struct Play {
    pub played_at: String,
    pub artist: String,
    pub title: String,
    /// `None` for a song that is not in the library.
    #[serde(default)]
    pub file: Option<String>,
}

impl Statistics {
    /// Has everything read again, and shows the old until then.
    pub fn reload(&mut self) {
        self.overview.reload();
        self.albums.reload();
        self.sections.reload();
        self.history.reload();
    }

    pub fn read_overview(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if self.overview.is_new() && !self.overview.loading {
            shared.read(ui, &mut self.overview, |model| &mut model.stats.overview, args!["stats"]);
        }
        if self.albums.is_new() && !self.albums.loading {
            let args = args!["albums", "--sort=plays"];
            shared.read(ui, &mut self.albums, |model| &mut model.stats.albums, args);
        }
    }

    pub fn read_sections(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if self.sections.is_new() && !self.sections.loading {
            shared.read(ui, &mut self.sections, |model| &mut model.stats.sections, args!["stats", "all"]);
        }
    }

    pub fn read_history(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if self.history.is_new() && !self.history.loading {
            let args = args!["history", "--limit=200"];
            shared.read(ui, &mut self.history, |model| &mut model.stats.history, args);
        }
    }
}
