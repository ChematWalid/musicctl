//! The keys and the menu of the chosen song.

use cpui::{IconName, Key, Response, Shortcut, Ui};

use super::QueueEvent;
use crate::state::queue::QueueTrack;

/// The keys that move a song, which belong to the whole window.
#[derive(Clone, Copy, Debug, Default)]
pub struct MoveKeys {
    /// What is said in the menu.
    pub up: Option<Shortcut>,
    pub down: Option<Shortcut>,
    /// Pressed now.
    pub pressed: Option<Direction>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Direction {
    Up,
    Down,
}

/// What the user does to the song at `i`, from 0, of `tracks`; the one at `current` plays. Also returns
/// whether its menu is open.
pub fn actions(
    ui: &mut Ui<'_>,
    table: &Response,
    tracks: &[QueueTrack],
    (i, current): (usize, usize),
    keys: &MoveKeys,
) -> (Option<QueueEvent>, bool) {
    let id = || tracks[i].id.clone();
    let plays = i == current;
    // To the gap on the other side of its neighbour, unless that is the song that plays.
    let up = (!plays && i > 0 && i - 1 != current).then(|| QueueEvent::Move(id(), i - 1));
    let down = (!plays && i + 1 < tracks.len() && i + 1 != current).then(|| QueueEvent::Move(id(), i + 2));
    let mut event = match keys.pressed {
        Some(Direction::Up) => up.clone(),
        Some(Direction::Down) => down.clone(),
        None => None,
    };
    if !plays && ui.key_pressed_on(table, Key::Delete) {
        event = Some(QueueEvent::Remove(id()));
    }
    let chosen = menu(ui, table, &id(), plays, [("Move up", keys.up, up), ("Move down", keys.down, down)]);
    let open = chosen.is_some();
    (chosen.flatten().or(event), open)
}

/// The menu for the song `id`: `None` while it is closed, and what was chosen in it.
fn menu(
    ui: &mut Ui<'_>,
    table: &Response,
    id: &str,
    plays: bool,
    moves: [(&str, Option<Shortcut>, Option<QueueEvent>); 2],
) -> Option<Option<QueueEvent>> {
    ui.context_menu(table).children(|ui| {
        let mut event = None;
        if ui.menu_item("Play now").icon(IconName::Play).disabled(plays).clicked() {
            event = Some(QueueEvent::Jump(id.to_owned()));
        }
        ui.menu_separator();
        for (name, shortcut, moved) in moves {
            let mut item = ui.menu_item(name).disabled(moved.is_none());
            if let Some(shortcut) = shortcut {
                item = item.shortcut(shortcut);
            }
            if item.clicked() {
                event = moved;
            }
        }
        ui.menu_separator();
        if ui.menu_item("Remove from the queue").icon(IconName::Close).disabled(plays).clicked() {
            event = Some(QueueEvent::Remove(id.to_owned()));
        }
        event
    })
}

#[cfg(test)]
mod tests {
    use cpui::App;
    use cpui_test::Harness;

    use super::*;

    struct Pressed {
        song: usize,
        direction: Direction,
        event: Option<QueueEvent>,
    }

    impl App for Pressed {
        fn ui(&mut self, ui: &mut Ui<'_>) {
            let track = |id: &str| QueueTrack { id: id.into(), ..QueueTrack::default() };
            let tracks = ["a", "b", "c", "d"].map(track);
            let table = ui.button("Table").response();
            let keys = MoveKeys { pressed: Some(self.direction), ..MoveKeys::default() };
            self.event = actions(ui, &table, &tracks, (self.song, 1), &keys).0;
        }
    }

    #[test]
    fn keys_move_a_song_but_not_past_the_one_that_plays() {
        let press = |song, direction| Harness::new(Pressed { song, direction, event: None }).app.event;
        let to = |id: &str, gap| Some(QueueEvent::Move(id.into(), gap));
        assert_eq!(press(3, Direction::Up), to("d", 2));
        assert_eq!(press(2, Direction::Down), to("c", 4));
        assert_eq!(press(2, Direction::Up), None);
        assert_eq!(press(3, Direction::Down), None);
        assert_eq!(press(0, Direction::Down), None);
        assert_eq!(press(1, Direction::Down), None);
    }
}
