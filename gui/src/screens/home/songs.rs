//! Songs of the library on Home.

use cpui::{IconName, Response, Ui};

use super::asked::Asked;
use super::sections::{Done, Drawer};
use crate::components::link_text::artist_words;
use crate::components::menus::song::SongMenu;
use crate::components::shelf::Shelf;
use crate::components::song_card::{Sign, SongCard, SongCardEvent};
use crate::state::asked::SongAction;
use crate::state::covers::Art;
use crate::state::library::Track;
use crate::state::picked::{Named, Picked};
use crate::state::shared::Shared;
use crate::theme::size;

impl Drawer<'_> {
    pub fn songs(&mut self, ui: &mut Ui<'_>, shelf: &Shelf<'_>, id: &str, songs: &[Track]) -> Done {
        let current = self.player.current();
        let mut asked = None;
        let went = shelf.show(
            ui,
            songs.len(),
            |_| {},
            |_| {},
            |ui, i, tab_stop| {
                let song = &songs[i];
                let playing = current.filter(|(file, _)| *file == song.file).map(|(_, playing)| playing);
                let art = self.shared.covers.track(ui, &song.file, size::COVER_CARD);
                let (event, area) =
                    ui.key(&song.file, |ui| song_card(ui, song, &art, playing, self.shared, tab_stop));
                let on_it = |action| Asked::Song {
                    section: id.to_owned(),
                    place: i,
                    song: Box::new(song.clone()),
                    action,
                };
                if let Some(event) = event {
                    asked = Some(match event {
                        SongCardEvent::Menu(action) => on_it(action),
                        SongCardEvent::Drag => Asked::Drag(Picked::song(Named::from(song))),
                        SongCardEvent::Page(page) => on_it(SongAction::Open(page)),
                        _ if playing.is_some() => Asked::Toggle,
                        _ => on_it(SongAction::Play),
                    });
                }
                area
            },
        );
        (asked, went)
    }
}

/// A song of the library.
fn song_card(
    ui: &mut Ui<'_>,
    song: &Track,
    art: &Art,
    playing: Option<bool>,
    shared: &Shared,
    tab_stop: bool,
) -> (Option<SongCardEvent<SongAction>>, Response) {
    let liked = shared.likes.has(&song.file);
    let menu = SongMenu::of(&[song], liked, shared.known_playlists());
    let menu = SongMenu { locked: shared.editing, lyrics: shared.lyrics.wanted(&song.file), ..menu };
    let card = SongCard {
        title: &song.title,
        page: None,
        artists: &artist_words(&song.artist, &song.artists),
        note: "",
        sign: Sign::None,
        art,
        of: &song.file,
        playing,
        main: match playing {
            None => (IconName::Play, "Play", "Play from here"),
            Some(true) => (IconName::Pause, "Pause", "Pause"),
            Some(false) => (IconName::Play, "Resume", "Resume"),
        },
        opens: false,
        tab_stop,
        menu: &|| menu.menu(),
    };
    card.show(ui)
}
