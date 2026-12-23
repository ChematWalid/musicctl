//! A song that musicctl suggests, among others: listen to it, download it, or do not see it again.

use cpui::{IconName, Response, Ui};

use super::link_text::Words;
use super::playlist_menu::target_items;
use super::song_card::{Sign, SongCard, SongCardEvent};
use super::suggestion_row::SuggestionEvent;
use crate::state::covers::Art;
use crate::state::library::Playlist;
use crate::state::suggestions::{Progress, Suggestion};

/// `playlists` are those that it can be added to. Returns what was asked, and the area that takes the keyboard.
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
    let free = !matches!(progress, Progress::Downloading(_));
    let card = SongCard {
        title: &song.title,
        page: None,
        artists: &[Words::plain(&song.artist)], // the library may not have them
        note: &note,
        sign,
        art,
        of: song.cover_name(),
        playing: match progress {
            Progress::Previewed { playing } => Some(*playing),
            _ => None,
        },
        main,
        more: (IconName::Plus, "Add or hide", "Download it, or not interested"),
        opens: false,
        tab_stop,
        menu: &|ui| menu(ui, playlists, free),
    };
    let (used, area) = card.show(ui);
    let event = used.map(|used| match used {
        SongCardEvent::Menu(chosen) => chosen,
        SongCardEvent::Play | SongCardEvent::Open | SongCardEvent::Page(_) => event,
    });
    (event, area)
}

/// `free`: it is not being downloaded.
fn menu(ui: &mut Ui<'_>, playlists: &[Playlist], free: bool) -> Option<SuggestionEvent> {
    let mut chosen = None;
    ui.submenu("Download and add to").icon(IconName::Plus).disabled(!free).children(|ui| {
        chosen = target_items(ui, playlists).map(SuggestionEvent::Add);
    });
    let hide = ui.menu_item("Not interested").icon(IconName::Close).disabled(!free).clicked();
    hide.then_some(SuggestionEvent::Dismiss).or(chosen)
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
