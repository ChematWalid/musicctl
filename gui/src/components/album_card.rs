//! An album among others.

use cpui::{IconName, Response, Ui};

use super::link_text::artist_words;
use super::song_card::{Sign, SongCard, SongCardEvent};
use crate::state::covers::Art;
use crate::state::library::Source;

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
}

impl AlbumCard<'_> {
    /// Returns what was asked, from the menu the page to open; and the area that takes the keyboard.
    pub fn show(&self, ui: &mut Ui<'_>) -> (Option<SongCardEvent<Source>>, Response) {
        let title = self.source.title();
        let artist = match self.source {
            Source::Album { artist, .. } => artist.as_str(),
            _ => "",
        };
        let menu = |ui: &mut Ui<'_>| {
            let album = ui.menu_item("Go to album").clicked().then(|| self.source.clone());
            let named = !artist.is_empty() && ui.menu_item("Go to artist").clicked();
            named.then(|| Source::Artist(artist.to_owned())).or(album)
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
            more: (IconName::More, "More about", "More"),
            opens: true,
            tab_stop: self.tab_stop,
            menu: &menu,
        };
        card.show(ui)
    }
}
