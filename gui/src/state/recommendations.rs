//! Songs that the user may like.

use cpui::Ui;
use serde::Deserialize;
use serde_json::{Value, json};

use super::shared::Shared;

#[derive(Deserialize)]
pub struct Recommendations {
    pub recommendations: Vec<Song>,
}

#[derive(Clone, Deserialize)]
pub struct Song {
    pub artist: String,
    pub title: String,
    pub url: String,
    /// The song it was found by.
    #[serde(default)]
    pub seed: String,
}

impl Shared {
    /// Downloads `songs` into `playlist`.
    pub fn download_recommended(&mut self, ui: &Ui<'_>, songs: &[Song], playlist: &str) {
        let song = |song: &Song| json!({"url": song.url, "artist": song.artist, "title": song.title});
        let songs: Vec<Value> = songs.iter().map(song).collect();
        self.download_songs(ui, &Value::from(songs), playlist);
    }
}
