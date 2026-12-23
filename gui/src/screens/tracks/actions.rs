//! What can be done with the songs that are shown or selected.

use cpui::Ui;

use crate::components::track_actions::{TrackAction, TrackActions};
use crate::state::browse::Browse;
use crate::state::library::Source;
use crate::state::playlists::Target;
use crate::state::queue::Place;
use crate::state::shared::Shared;

pub fn actions<'a>(browse: &Browse, shared: &'a Shared) -> TrackActions<'a> {
    TrackActions {
        shown: browse.shown().len(),
        selected: browse.selection.len(),
        pinned: browse.selected().iter().any(|t| t.pinned),
        liked: browse.selected().iter().all(|t| shared.likes.has(&t.file)),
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
        TrackAction::Remove => browse.remove(ui, shared),
        TrackAction::Move(gap) => browse.move_selected(ui, shared, gap),
        TrackAction::MoveTo => browse.move_to_typed(ui, shared),
        TrackAction::Unpin => browse.unpin(ui, shared),
        TrackAction::Deselect => browse.selection.clear(),
    }
}
