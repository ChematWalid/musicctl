//! Songs found by their names, for lists that name no files.

use std::collections::HashMap;

use crate::state::client::Client;
use crate::state::library::{self, Source};

/// The files of the library by what their songs are called.
#[derive(Default)]
pub struct Labels {
    by_label: HashMap<String, String>,
    /// The first song of each artist.
    by_artist: HashMap<String, String>,
}

impl Labels {
    pub fn read(client: &dyn Client) -> Result<Labels, String> {
        let mut labels = Labels::default();
        for track in library::tracks(client, &Source::Library, "")? {
            let names = [track.label, format!("{} - {}", track.artist, track.title)];
            for name in names {
                labels.by_label.entry(name.to_lowercase()).or_insert_with(|| track.file.clone());
            }
            labels.by_artist.entry(track.artist.to_lowercase()).or_insert(track.file);
        }
        Ok(labels)
    }

    /// The file of `Artist - Title`.
    pub fn file(&self, label: &str) -> Option<&str> {
        self.by_label.get(&label.to_lowercase()).map(String::as_str)
    }

    /// The file of a song of the artist called `name`.
    pub fn first_of(&self, name: &str) -> Option<&str> {
        self.by_artist.get(&name.to_lowercase()).map(String::as_str)
    }
}
