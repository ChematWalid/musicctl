//! What stands for a playlist, wherever it is shown: the picture that the user chose, else covers of its songs.

use std::path::Path;
use std::sync::Arc;

use cpui::Ui;

use super::{Art, Covers, pixels};
use crate::state::library::Playlist;

impl Covers {
    /// Its own picture, else one cover of its songs.
    pub fn of_playlist(&mut self, ui: &Ui<'_>, playlist: &Playlist, side: f32) -> Art {
        if let Some(own) = self.own(ui, playlist, side) {
            return own;
        }
        match self.several(ui, playlist.front.iter().map(String::as_str), 1, side) {
            None => Art::Waiting,
            Some(art) => art.into_iter().next().unwrap_or(Art::None),
        }
    }

    /// Its own picture, else the [`Covers::mosaic`] of its songs.
    pub fn mosaic_of(&mut self, ui: &Ui<'_>, playlist: &Playlist, side: f32) -> Option<Vec<Art>> {
        let own = self.own(ui, playlist, side).map(|own| vec![own]);
        own.or_else(|| self.mosaic(ui, playlist.front.iter().map(String::as_str), side))
    }

    /// `None` without one, also when it cannot be drawn.
    fn own(&mut self, ui: &Ui<'_>, playlist: &Playlist, side: f32) -> Option<Art> {
        let path: Arc<Path> = Arc::from(Path::new(playlist.cover.as_ref()?));
        let art = self.picture(path, pixels(ui, side));
        (art != Art::None).then_some(art)
    }
}
