//! What plays after this song.

use cpui::Ui;

use super::Music;
use crate::components::loaded::loaded;
use crate::components::menus::known::Known;
use crate::components::queue_list::{QueueEvent, QueueList};
use crate::state::client::State;
use crate::state::covers::Art;
use crate::state::dragging::Dragged;
use crate::state::picked::Picked;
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
                let Shared { covers, playlists, likes, .. } = &mut *shared;
                let known = Known { playlists: playlists.value.as_deref().unwrap_or_default(), likes };
                let list = QueueList { tracks, repeat: now.repeat, playing, keys, known };
                event = list.show(ui, |ui, file| {
                    file.map_or(Art::None, |file| covers.track(ui, file, size::COVER_ROW))
                });
            });
            event
        }
    });
    match event {
        Some(QueueEvent::Jump(id)) => queue.jump(ui, shared, &id),
        Some(QueueEvent::Remove(id)) => queue.remove(ui, shared, &id),
        Some(QueueEvent::Move(id, gap)) => queue.move_to(ui, shared, &id, gap),
        Some(QueueEvent::Clear) => queue.clear(ui, shared),
        Some(QueueEvent::Song(song, action)) => {
            shared.later(ui, |model, ui| model.on_songs(ui, &Picked::song(song), action));
        }
        Some(QueueEvent::Dragged(song)) => shared.dragged = Some(Dragged::new(Picked::song(song))),
        Some(QueueEvent::PlayLibrary) => shared.play_library(ui),
        None => {}
    }
}
