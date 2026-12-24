//! The keys and the menu of the chosen song.

use cpui::{IconName, Key, Rect, Response, Ui};

use super::QueueEvent;
use crate::components::menus::known::Known;
use crate::components::menus::song::SongMenu;
use crate::components::menus::{Menu, Spot, menu_on};
use crate::nav::Command;
use crate::state::picked::Named;
use crate::state::queue::QueueTrack;

/// The keys that move a song, which belong to the whole window.
#[derive(Clone, Copy, Debug, Default)]
pub struct MoveKeys {
    /// Pressed now.
    pub pressed: Option<Direction>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Direction {
    Up,
    Down,
}

/// What the user does to the song at `i`, from 0, of `tracks`; the one at `current` plays. Also returns
/// whether its menu is open, which opens at `place` by the keyboard.
pub fn actions(
    ui: &mut Ui<'_>,
    (table, place): (&Response, Rect),
    tracks: &[QueueTrack],
    (i, current): (usize, usize),
    keys: &MoveKeys,
    known: Known<'_>,
) -> (Option<QueueEvent>, bool) {
    let (up, down) = moves(tracks, (i, current));
    let mut event = match keys.pressed {
        Some(Direction::Up) => up,
        Some(Direction::Down) => down,
        None => None,
    };
    if i != current && ui.key_pressed_on(table, Key::Delete) {
        event = Some(QueueEvent::Remove(tracks[i].id.clone()));
    }
    let spot = Spot { target: table, keys: table, place };
    let shown = menu_on(ui, spot, || queue_menu(tracks, (i, current), known));
    (shown.event.or(event), shown.open)
}

/// Up and down: to the gap on the other side of its neighbour, unless that is the song that plays.
fn moves(tracks: &[QueueTrack], (i, current): (usize, usize)) -> (Option<QueueEvent>, Option<QueueEvent>) {
    let to = |gap| QueueEvent::Move(tracks[i].id.clone(), gap);
    let plays = i == current;
    let up = (!plays && i > 0 && i - 1 != current).then(|| to(i - 1));
    let down = (!plays && i + 1 < tracks.len() && i + 1 != current).then(|| to(i + 2));
    (up, down)
}

/// The menu of the song at `i`, from 0, of `tracks`; the one at `current` plays.
pub fn queue_menu(tracks: &[QueueTrack], (i, current): (usize, usize), known: Known<'_>) -> Menu<QueueEvent> {
    let track = &tracks[i];
    let id = || track.id.clone();
    let plays = i == current;
    let (up, down) = moves(tracks, (i, current));
    let mut menu = Menu::default();
    menu.item("Play now", QueueEvent::Jump(id())).icon(IconName::Play).when(!plays);
    let (can_up, can_down) = (up.is_some(), down.is_some());
    menu.item("Move up", up.unwrap_or(QueueEvent::Clear)).key(Command::MoveUp).when(can_up);
    menu.item("Move down", down.unwrap_or(QueueEvent::Clear)).key(Command::MoveDown).when(can_down);
    menu.item("Remove from the queue", QueueEvent::Remove(id())).icon(IconName::Close).when(!plays);
    menu.line();
    menu.append(song_items(track, known));
    menu
}

/// What can be done with it as a song of the library, if it is one.
///
/// The song is played and moved as an entry of this list.
fn song_items(track: &QueueTrack, known: Known<'_>) -> Menu<QueueEvent> {
    let Some(file) = &track.file else { return Menu::default() };
    let song = Named { file: file.clone(), label: track.label.clone(), title: track.title.clone() };
    let menu = SongMenu::one(&track.artist, &track.artists, known.likes.has(file), known.playlists);
    let menu = SongMenu { current: true, lyrics: known.lyrics.wanted(file), ..menu }.menu();
    menu.map(&|action| QueueEvent::Song(song.clone(), action))
}

#[cfg(test)]
mod tests {
    use cpui::App;
    use cpui_test::Harness;

    use super::*;
    use crate::state::likes::Likes;
    use crate::state::lyrics::SongLyrics;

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
            let keys = MoveKeys { pressed: Some(self.direction) };
            let known = Known { playlists: &[], likes: &Likes::default(), lyrics: &SongLyrics::default() };
            let table = (&table, table.rect());
            self.event = actions(ui, table, &tracks, (self.song, 1), &keys, known).0;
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
