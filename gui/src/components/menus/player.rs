//! The menu of the song that plays.

use cpui::IconName;

use super::Menu;
use super::song::SongMenu;
use super::targets::target_menu;
use crate::components::player_bar::PlayerEvent;
use crate::nav::Command;
use crate::state::client::Playback;
use crate::state::library::{Playlist, Source};

/// What the menu needs to know besides what plays.
#[derive(Clone, Copy)]
pub struct PlayingMenu<'a> {
    pub now: &'a Playback,
    pub liked: bool,
    /// Whether there may be lyrics to look for.
    pub lyrics: bool,
    /// The list that it comes from, if it can be shown.
    pub from: Option<&'a Source>,
    pub playlists: &'a [Playlist],
}

impl PlayingMenu<'_> {
    /// That of the song, and what belongs to the player. A song that is not in the library has less.
    pub fn menu(&self) -> Menu<PlayerEvent> {
        let now = self.now;
        let mut menu = Menu::default();
        if now.file.is_some() {
            let artist = now.artist.as_deref().unwrap_or_default();
            let song = SongMenu::one(artist, &now.artists, self.liked, self.playlists);
            let (album, by) = (now.album.as_deref(), now.album_artist.as_deref());
            let song = SongMenu { current: true, lyrics: self.lyrics, ..song }
                .with_album(album.unwrap_or_default(), by.unwrap_or_default());
            menu = song.menu().map(&PlayerEvent::Song);
        } else if now.preview {
            let targets = target_menu(self.playlists).map(&PlayerEvent::Add);
            menu.more("Download and add to", targets).icon(IconName::Download);
        }
        menu.line();
        if let Some(from) = self.from {
            menu.item(format!("Go to {}", list_name(from)), PlayerEvent::Open(from.clone()));
        }
        menu.item("Up next", PlayerEvent::UpNext)
            .icon(IconName::ListOrdered)
            .key(Command::UpNext)
            .when(now.has_song());
        menu.item("Stop", PlayerEvent::Stop)
            .icon(IconName::Stop)
            .key(Command::Stop)
            .when(now.player.is_some());
        menu
    }
}

/// What a list is called in a sentence.
pub fn list_name(source: &Source) -> String {
    match source {
        Source::Library => "the library".to_owned(),
        Source::Playlist(_) | Source::Artist(_) | Source::Album { .. } => source.title(),
        Source::Search(words) | Source::Within { words, .. } => format!("“{words}”"),
    }
}
