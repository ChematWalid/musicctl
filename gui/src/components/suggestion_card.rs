//! A song that musicctl suggests, among others: listen to it, download it, or do not see it again.

use cpui::{IconName, Response, Ui};

use super::link_text::Words;
use super::menus::thing::suggestion_menu;
use super::song_card::{Sign, SongCard, SongCardEvent};
use super::suggestion_row::SuggestionEvent;
use crate::state::covers::Art;
use crate::state::library::Playlist;
use crate::state::suggestions::{Progress, Suggestion};

/// `playlists` are those that it can be added to. Returns what was asked, and the area that takes the keyboard.
///
/// The artist is no link, as the library may not have them.
pub fn suggestion_card(
    ui: &mut Ui<'_>,
    song: &Suggestion,
    progress: &Progress,
    art: &Art,
    playlists: &[Playlist],
    tab_stop: bool,
) -> (Option<SuggestionEvent>, Response) {
    let (sign, note) = state(progress);
    let (main, event) = listen(progress);
    let card = SongCard {
        title: &song.title,
        page: None,
        artists: &[Words::plain(&song.artist)],
        note: &note,
        sign,
        art,
        of: song.cover_name(),
        playing: match progress {
            Progress::Previewed { playing } => Some(*playing),
            _ => None,
        },
        main,
        opens: false,
        tab_stop,
        menu: &|| suggestion_menu(progress, playlists, None),
    };
    let (used, area) = card.show(ui);
    let event = used.and_then(|used| match used {
        SongCardEvent::Menu(chosen) => Some(chosen),
        SongCardEvent::Drag => None,
        SongCardEvent::Play | SongCardEvent::Open | SongCardEvent::Page(_) => Some(event),
    });
    (event, area)
}

/// What can be heard now.
fn listen(progress: &Progress) -> ((IconName, &'static str, &'static str), SuggestionEvent) {
    match progress {
        Progress::Loading { .. } => ((IconName::Close, "Cancel", "Cancel"), SuggestionEvent::Cancel),
        Progress::Previewed { .. } => ((IconName::Stop, "Stop", "Stop the preview"), SuggestionEvent::Stop),
        Progress::InLibrary => ((IconName::Play, "Play", "Play"), SuggestionEvent::Play),
        Progress::New | Progress::Downloading(_) => {
            ((IconName::Play, "Preview", "Listen without downloading"), SuggestionEvent::Preview)
        }
        Progress::Blocked(_) => ((IconName::Play, "Try again", "Try again"), SuggestionEvent::Preview),
    }
}

/// How it is with the song, in few words.
fn state(progress: &Progress) -> (Sign, String) {
    let (sign, words) = match progress {
        Progress::New => (Sign::Icon(IconName::Cloud), "Not downloaded"),
        Progress::Loading { .. } => (Sign::Busy, "Loading…"),
        Progress::Previewed { playing: true } => (Sign::None, "Preview plays"),
        Progress::Previewed { playing: false } => (Sign::None, "Preview is paused"),
        Progress::Downloading(Some(done)) => {
            return (Sign::Busy, format!("Downloading… {:.0} %", done * 100.0));
        }
        Progress::Downloading(None) => (Sign::Busy, "Downloading…"),
        Progress::InLibrary => (Sign::Icon(IconName::Check), "In your library"),
        Progress::Blocked(_) => (Sign::Icon(IconName::Cloud), "No preview"),
    };
    (sign, words.to_owned())
}
