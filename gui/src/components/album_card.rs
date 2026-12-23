//! An album among others.

use cpui::{IconName, Response, Ui};

use super::link_text::artist_words;
use super::menus::song::collection_menu;
use super::song_card::{Sign, SongCard, SongCardEvent};
use crate::state::asked::SongAction;
use crate::state::covers::Art;
use crate::state::library::{Playlist, Source};

pub struct AlbumCard<'a> {
    /// A [`Source::Album`].
    pub source: &'a Source,
    pub note: &'a str,
    pub art: &'a Art,
    /// Names the cover, see [`cover`](super::cover::cover).
    pub of: &'a str,
    /// Whether it plays or is paused; `None` if something else is in the player.
    pub playing: Option<bool>,
    pub tab_stop: bool,
    /// Those that its songs can be added to.
    pub playlists: &'a [Playlist],
}

impl AlbumCard<'_> {
    /// Returns what was asked, and the area that takes the keyboard.
    pub fn show(&self, ui: &mut Ui<'_>) -> (Option<SongCardEvent<SongAction>>, Response) {
        let title = self.source.title();
        let artist = match self.source {
            Source::Album { artist, .. } => artist.as_str(),
            _ => "",
        };
        let card = SongCard {
            title: &title,
            page: Some(self.source.clone()),
            artists: &artist_words(artist, &[]),
            note: self.note,
            sign: Sign::None,
            art: self.art,
            of: self.of,
            playing: self.playing,
            main: (IconName::Play, "Play", "Play"),
            opens: true,
            tab_stop: self.tab_stop,
            menu: &|| collection_menu(self.source, artist, self.playlists),
        };
        card.show(ui)
    }
}
