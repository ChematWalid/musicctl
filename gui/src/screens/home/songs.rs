//! Songs of the library on Home.

use cpui::{IconName, Response, Ui};

use super::asked::Asked;
use super::sections::{Done, Drawer};
use crate::components::link_text::artist_words;
use crate::components::shelf::Shelf;
use crate::components::song_card::{Sign, SongCard, SongCardEvent};
use crate::components::track_actions::{TrackAction, TrackActions};
use crate::state::covers::Art;
use crate::state::library::Track;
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
                if let Some(action) = event {
                    asked = Some(Asked::Song {
                        section: id.to_owned(),
                        place: i,
                        song: Box::new(song.clone()),
                        action,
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
) -> (Option<TrackAction>, Response) {
    let liked = shared.likes.has(&song.file);
    let actions = TrackActions::of_song(song, liked, shared.editing, shared.known_playlists());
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
        more: (IconName::More, "More about", "More"),
        opens: false,
        tab_stop,
        menu: &|ui| actions.menu(ui),
    };
    let (event, area) = card.show(ui);
    let action = event.map(|event| match event {
        SongCardEvent::Menu(action) => action,
        SongCardEvent::Page(page) => TrackAction::Open(page),
        _ if playing.is_some() => TrackAction::Toggle,
        _ => TrackAction::Play,
    });
    (action, area)
}
