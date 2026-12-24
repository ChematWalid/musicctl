//! How a section looks, by what is in it.

use cpui::{Response, Ui};

use super::asked::Asked;
use crate::components::album_card::AlbumCard;
use crate::components::first_steps::ask_for_suggestions;
use crate::components::menus::playlist::PlaylistMenu;
use crate::components::menus::song::collection_menu;
use crate::components::menus::{Spot, menu_on};
use crate::components::playlist_card::CardEvent;
use crate::components::resume_row::ResumeRow;
use crate::components::shelf::{Shelf, ShelfEvent};
use crate::components::song_card::SongCardEvent;
use crate::state::client::State;
use crate::state::collections::Album;
use crate::state::daily::Daily;
use crate::state::home::{Items, Resume, Section};
use crate::state::library::Source;
use crate::state::picked::Picked;
use crate::state::player::Player;
use crate::state::shared::Shared;
use crate::state::suggestions::Suggestions;
use crate::text::{clock, count_tracks};
use crate::theme::{size, space};

/// Draws sections with what they need to know.
pub struct Drawer<'a> {
    pub shared: &'a mut Shared,
    pub suggestions: &'a Suggestions,
    pub daily: &'a Daily,
    pub player: &'a Player,
    /// The answer about recommended songs is being saved.
    pub answering: bool,
    /// There is a list to go on with: its button is the one that stands out.
    pub continues: bool,
    /// Music played since the sections were read.
    pub behind: bool,
    /// The sections are being read again.
    pub reading: bool,
}

/// What was asked, and what the row itself wants.
pub type Done = (Option<Asked>, Option<ShelfEvent>);

/// Whether the arrows can go there.
pub fn has_cards(section: &Section) -> bool {
    match &section.items {
        Items::Resume(_) => false,
        Items::Days(playlists) | Items::Playlists(playlists) => !playlists.is_empty(),
        Items::Suggestions(songs) => !songs.is_empty(),
        Items::Songs(songs) => !songs.is_empty(),
        Items::Albums(albums) => !albums.is_empty(),
    }
}

impl Drawer<'_> {
    /// `enter`: the keyboard comes from another section.
    pub fn section(&mut self, ui: &mut Ui<'_>, section: &Section, enter: bool) -> Done {
        let shelf = Shelf { title: &section.title, about: &section.reason, more: None, enter };
        match &section.items {
            Items::Resume(resume) => (self.resume(ui, &section.title, resume), None),
            Items::Days(playlists) => self.days(ui, &Shelf { more: Some("Show all"), ..shelf }, playlists),
            Items::Playlists(playlists) => {
                self.playlists(ui, &Shelf { more: Some("Show all"), ..shelf }, playlists, |_| None)
            }
            Items::Suggestions(_) if section.asks => {
                let (mut allowed, answering) = (None, self.answering);
                let above = |ui: &mut Ui<'_>| allowed = ask_for_suggestions(ui, answering);
                let went = shelf.show(ui, 0, |_| {}, above, no_card);
                (allowed.map(Asked::Allow), went)
            }
            Items::Suggestions(songs) => self.found(ui, &shelf, songs, section.made),
            Items::Songs(songs) => self.songs(ui, &shelf, &section.id, songs),
            Items::Albums(albums) => self.albums(ui, &shelf, albums),
        }
    }

    /// The usual menu of `source`. The library has none.
    fn list_menu(&self, ui: &mut Ui<'_>, spot: Spot<'_>, source: &Source) -> Option<Asked> {
        let playlists = self.shared.known_playlists();
        match source {
            Source::Playlist(name) => {
                let playlist = playlists.iter().find(|playlist| playlist.name == *name)?;
                let menu = menu_on(ui, spot, || PlaylistMenu::of(playlist, false).menu());
                Some(Asked::Playlist(name.clone(), CardEvent::Menu(menu.event?)))
            }
            Source::Artist(_) | Source::Album { .. } => {
                let menu = menu_on(ui, spot, || collection_menu(source, "", playlists));
                Some(Asked::Album(source.clone(), menu.event?))
            }
            Source::Library | Source::Search(_) | Source::Within { .. } => None,
        }
    }

    /// The list to go on with; from when music plays, that.
    ///
    /// After the music stops, the player still knows its last song; the answer is about the list before. The
    /// name comes last: one in Arabic would turn the numbers after it around.
    fn resume(&mut self, ui: &mut Ui<'_>, title: &str, resume: &Resume) -> Option<Asked> {
        let now = &self.player.now;
        let live = !now.preview && (now.player.is_some() || self.behind && now.has_song());
        let playing = live && now.state == State::Playing;
        let place = match resume.seconds {
            0.0 => String::new(),
            seconds => format!(", at {}", clock(seconds)),
        };
        let left = format!("{} of {} left{place}", resume.left, count_tracks(resume.tracks));
        let mut about = format!("{left} · {}", resume.label);
        let (mut file, mut name) = (resume.file.clone(), resume.title.clone());
        let mut source = resume.source.as_ref().and_then(|source| source.page());
        if live {
            file = now.file.clone().unwrap_or_default();
            name = now.title.clone().unwrap_or_default();
            about = now.artist.clone().unwrap_or_default();
            source = self.player.source();
        }
        let source = source.filter(|source| self.shared.has(source));
        let art = self.shared.covers.track(ui, &file, size::COVER_HEADER_LOW);
        ui.column().w_fill().gap(space::SMALL).children(|ui| {
            ui.heading(if now.player.is_some() && live { "Now" } else { title });
            let row = ResumeRow {
                art: &art,
                of: &file,
                title: &name,
                about: &about,
                playing,
                page: source.as_ref(),
            };
            let (event, spot) = row.show(ui);
            let spot = spot.as_ref().map(|(row, button)| Spot::with_keys(row, button));
            let asked = source.as_ref().zip(spot).and_then(|(source, spot)| self.list_menu(ui, spot, source));
            asked.or(event.map(|event| Asked::Resume(event, source, live)))
        })
    }

    fn albums(&mut self, ui: &mut Ui<'_>, shelf: &Shelf<'_>, albums: &[Album]) -> Done {
        let mut asked = None;
        let went = shelf.show(
            ui,
            albums.len(),
            |_| {},
            |_| {},
            |ui, i, tab_stop| {
                let (album, source) = (&albums[i], albums[i].source());
                let art = self.shared.covers.track(ui, &album.file, size::COVER_CARD);
                let (note, playing) = (count_tracks(album.tracks), self.player.plays(&source));
                let card = AlbumCard {
                    source: &source,
                    note: &note,
                    art: &art,
                    of: &album.file,
                    playing,
                    tab_stop,
                    playlists: self.shared.known_playlists(),
                };
                let (event, area) = ui.key((&album.name, &album.artist), |ui| card.show(ui));
                if let Some(event) = event {
                    asked = Some(match event {
                        SongCardEvent::Play => Asked::PlayAll(source),
                        SongCardEvent::Open => Asked::Open(source),
                        SongCardEvent::Page(page) => Asked::Open(page),
                        SongCardEvent::Drag => Asked::Drag(Picked::all(source)),
                        SongCardEvent::Menu(action) => Asked::Album(source, action),
                    });
                }
                area
            },
        );
        (asked, went)
    }
}

/// For a row without cards.
fn no_card(_: &mut Ui<'_>, _: usize, _: bool) -> Response {
    unreachable!("there are no cards")
}
