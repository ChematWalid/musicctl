//! What can be done with the songs that are shown or selected.

use cpui::Ui;

use crate::components::menus::song::{EntryAction, InPlaylist, SongMenu};
use crate::components::track_actions::{TrackAction, TrackActions};
use crate::components::track_table::TrackTableEvents;
use crate::state::asked::SongAction;
use crate::state::browse::{Browse, Listed};
use crate::state::dragging::Draggable;
use crate::state::library::Source;
use crate::state::shared::Shared;

pub fn actions<'a>(browse: &'a Browse, shared: &'a Shared) -> TrackActions<'a> {
    let selected = browse.selected();
    let liked = selected.iter().all(|t| shared.likes.has(&t.file));
    let songs = SongMenu::of(&selected, liked, shared.known_playlists());
    let lyrics = selected.iter().any(|t| shared.lyrics.wanted(&t.file));
    let own = browse.source.playlist().filter(|_| browse.is_by_hand(shared));
    let entry = InPlaylist {
        own: own.map(|own| (own, shared.known_playlists())),
        pinned: selected.iter().any(|t| t.pinned),
        sortable: browse.movable(shared).is_some(),
        gaps: browse.gaps(),
        shown: browse.shown().len(),
    };
    TrackActions {
        songs: SongMenu { locked: shared.editing, lyrics, ..songs },
        entry: matches!(browse.source, Source::Playlist(_)).then_some(entry),
    }
}

/// What is gone cannot be liked and has no lyrics: it can only be taken out.
pub fn act(ui: &mut Ui<'_>, shared: &mut Shared, browse: &mut Browse, action: TrackAction) {
    match action {
        TrackAction::PlayAll => browse.play_all(ui, shared),
        TrackAction::Toggle => shared.later(ui, |model, ui| model.player.toggle(ui, &mut model.shared)),
        TrackAction::Shuffle => browse.shuffle(ui, shared),
        TrackAction::Songs(SongAction::Play) => browse.play_selected(ui, shared),
        TrackAction::Songs(action) => {
            let Some(mut picked) = browse.picked() else { return };
            if matches!(action, SongAction::Like(true) | SongAction::FetchLyrics) {
                let gone: Vec<_> = browse.selected().iter().map(|track| !track.is_there()).collect();
                let mut gone = gone.into_iter();
                picked.songs.retain(|_| gone.next() == Some(false));
            }
            shared.later(ui, move |model, ui| model.on_songs(ui, &picked, action));
        }
        TrackAction::Entry(EntryAction::Remove) => browse.remove(ui, shared),
        TrackAction::Entry(EntryAction::Move(gap)) => browse.move_selected(ui, shared, gap),
        TrackAction::Entry(EntryAction::MoveTo) => browse.move_to_typed(ui, shared),
        TrackAction::Entry(EntryAction::MoveInto(target)) => browse.move_selected_into(ui, shared, target),
        TrackAction::Entry(EntryAction::Unpin) => browse.unpin(ui, shared),
        TrackAction::Deselect => browse.selection.clear(),
    }
}

/// Plays a song of a list, opens the page of a name in it, or likes or drags it: what its row was used for.
pub fn use_songs(ui: &mut Ui<'_>, shared: &mut Shared, browse: &Browse, events: &TrackTableEvents) {
    if let Some(row) = events.activated {
        browse.play_from(ui, shared, row);
    }
    if let Some(source) = events.opened.clone() {
        shared.later(ui, |model, ui| model.open(ui, source));
    }
    if let Some(row) = events.dragged {
        shared.dragged = Listed { browse, shared }.lift(row, &browse.selection);
    }
    if let Some((row, like)) = events.liked
        && let Some(track) = browse.shown().get(row)
    {
        shared.like(ui, vec![track.file.clone()], like);
    }
}
