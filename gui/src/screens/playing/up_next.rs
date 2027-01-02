//! What plays after this song.

use cpui::Ui;

use super::Music;
use crate::components::loaded::loaded;
use crate::components::menus::known::Known;
use crate::components::menus::{Spot, menu_on};
use crate::components::queue_list::{Chosen, QueueEvent, QueueList, queue_menu};
use crate::components::track_stage::NextLine;
use crate::state::client::State;
use crate::state::covers::Art;
use crate::state::dragging::Draggable;
use crate::state::picked::Picked;
use crate::state::queue::{Queue, QueueTrack};
use crate::state::shared::Shared;
use crate::theme::{size, space};

pub fn up_next(ui: &mut Ui<'_>, shared: &mut Shared, Music { player, queue, keys, .. }: Music<'_>) {
    let now = &player.now;
    let area = ui.column().fill().py(space::MEDIUM);
    let event = area.children(|ui| match &now.player {
        None => {
            ui.text("What comes after this song is shown once it plays.").muted();
            None
        }
        Some(player) if !queue.is_known() => {
            ui.text(format_args!("Only mpv has a list that can be shown here, not {player}.")).muted();
            None
        }
        _ => {
            let mut event = None;
            loaded(ui, &queue.tracks, |ui, tracks| {
                let playing = now.state == State::Playing;
                let Shared { covers, playlists, likes, lyrics, dragged, .. } = &mut *shared;
                let known =
                    Known { playlists: playlists.value.as_deref().unwrap_or_default(), likes, lyrics };
                let dragged = dragged.as_ref();
                let list = QueueList { tracks, repeat: now.repeat, playing, keys, known, dragged };
                event = list.show(ui, &mut queue.selection, |ui, file| {
                    file.map_or(Art::None, |file| covers.track(ui, file, size::COVER_ROW))
                });
            });
            event
        }
    });
    if let Some(event) = event {
        on_queue(ui, shared, queue, event);
    }
}

/// The line below the cover about the song that comes `next`: a press plays it now, and its menu is that of
/// the queue.
pub fn on_next(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    queue: &mut Queue,
    next: &QueueTrack,
    (line, opened): NextLine,
) {
    let tracks = queue.tracks.value.as_deref().unwrap_or_default();
    let place = |found: &dyn Fn(&QueueTrack) -> bool| tracks.iter().position(found);
    let (Some(i), Some(current)) = (place(&|it| it.id == next.id), place(&|it| it.current)) else { return };
    let known = Known { playlists: shared.known_playlists(), likes: &shared.likes, lyrics: &shared.lyrics };
    let chosen = Chosen { tracks, songs: &[i], current };
    let menu = menu_on(ui, Spot::with_keys(&line.whole, &line.keys), || queue_menu(chosen, known));
    if let Some(source) = opened {
        shared.later(ui, |model, ui| model.open(ui, source));
    } else if let Some(event) = menu.event.or(line.used.then(|| QueueEvent::Jump(next.id.clone()))) {
        on_queue(ui, shared, queue, event);
    }
}

fn on_queue(ui: &mut Ui<'_>, shared: &mut Shared, queue: &mut Queue, event: QueueEvent) {
    match event {
        QueueEvent::Jump(id) => queue.jump(ui, shared, &id),
        QueueEvent::Remove(ids) => queue.remove(ui, shared, &ids),
        QueueEvent::Move(ids, gap) => drop(queue.move_to(ui, shared, &ids, gap)),
        QueueEvent::Next(ids) => queue.play_next(ui, shared, &ids),
        QueueEvent::Clear => queue.clear(ui, shared),
        QueueEvent::Songs(songs, action) => {
            shared.later(ui, |model, ui| model.on_songs(ui, &Picked::listed(songs), action));
        }
        QueueEvent::Dragged(i, chosen) => shared.dragged = queue.lift(i, &chosen),
        QueueEvent::Drop(deed) => shared.let_go(ui, deed),
        QueueEvent::PlayLibrary => shared.play_library(ui),
    }
}
