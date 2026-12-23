//! What can be done with the songs that are shown or selected.

use cpui::Ui;

use crate::components::link_text::{Words, album_words, artist_words};
use crate::components::track_actions::{TrackAction, TrackActions};
use crate::components::track_table::TrackTableEvents;
use crate::state::browse::Browse;
use crate::state::library::Source;
use crate::state::playlists::Target;
use crate::state::queue::Place;
use crate::state::shared::Shared;

pub fn actions<'a>(browse: &Browse, shared: &'a Shared) -> TrackActions<'a> {
    let selected = browse.selected();
    let one = match selected.as_slice() {
        [track] if !track.missing => Some(*track),
        _ => None,
    };
    let pages = |words: Vec<Words>| words.into_iter().filter_map(|words| words.to);
    TrackActions {
        artists: one.map_or(Vec::new(), |t| pages(artist_words(&t.artist, &t.artists)).collect()),
        album: one.and_then(|t| pages(album_words(&t.album, &t.album_artist)).next()),
        shown: browse.shown().len(),
        selected: browse.selection.len(),
        pinned: selected.iter().any(|t| t.pinned),
        liked: selected.iter().all(|t| shared.likes.has(&t.file)),
        in_playlist: matches!(browse.source, Source::Playlist(_)),
        sortable: browse.sortable().is_some(),
        gaps: browse.gaps(),
        editing: shared.editing,
        playlists: shared.known_playlists(),
    }
}

pub fn act(ui: &mut Ui<'_>, shared: &mut Shared, browse: &mut Browse, action: TrackAction) {
    match action {
        TrackAction::PlayAll => browse.play_all(ui, shared),
        TrackAction::Toggle => shared.later(ui, |model, ui| model.player.toggle(ui, &mut model.shared)),
        TrackAction::Play => browse.play_selected(ui, shared),
        TrackAction::PlayOnly => browse.play_only(ui, shared),
        TrackAction::PlayNext => browse.enqueue(ui, shared, Place::Next),
        TrackAction::Queue => browse.enqueue(ui, shared, Place::End),
        TrackAction::Shuffle => browse.shuffle(ui, shared),
        TrackAction::Add(Target::Existing(name)) => browse.add(ui, shared, &name),
        TrackAction::Add(Target::New) => browse.add_to_new(ui, shared),
        TrackAction::Like(like) => {
            // What is gone cannot be liked, only taken out.
            let there = browse.selected().into_iter().filter(|track| !like || !track.missing);
            let files: Vec<_> = there.map(|track| track.file.clone()).collect();
            shared.like(ui, files, like);
        }
        TrackAction::Open(source) => shared.later(ui, |model, ui| model.open(ui, source)),
        TrackAction::Remove => browse.remove(ui, shared),
        TrackAction::Move(gap) => browse.move_selected(ui, shared, gap),
        TrackAction::MoveTo => browse.move_to_typed(ui, shared),
        TrackAction::Unpin => browse.unpin(ui, shared),
        TrackAction::Deselect => browse.selection.clear(),
    }
}

/// Plays a song of a list, opens the page of a name in it, or likes it: what its row was used for.
pub fn use_songs(ui: &mut Ui<'_>, shared: &mut Shared, browse: &Browse, events: &TrackTableEvents) {
    if let Some(row) = events.activated {
        browse.play_from(ui, shared, row);
    }
    if let Some(source) = events.opened.clone() {
        shared.later(ui, |model, ui| model.open(ui, source));
    }
    if let Some((row, like)) = events.liked
        && let Some(track) = browse.shown().get(row)
    {
        shared.like(ui, vec![track.file.clone()], like);
    }
}
