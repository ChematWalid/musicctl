//! The keys and the menu of the chosen song.

use cpui::{IconName, Key, Rect, Response, Ui};

use super::QueueEvent;
use crate::components::menus::known::Known;
use crate::components::menus::song::SongMenu;
use crate::components::menus::{Menu, Spot, menu_on};
use crate::components::selection_bar::{Barred, add_button, remove_button, selection_bar};
use crate::nav::Command;
use crate::state::asked::SongAction;
use crate::state::picked::Named;
use crate::state::queue::QueueTrack;
use crate::text::count_tracks;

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

/// Some songs of the queue.
#[derive(Clone, Copy)]
pub struct Chosen<'a> {
    pub tracks: &'a [QueueTrack],
    /// Their places in `tracks`, from 0, in the order in which they play. None of several plays now.
    pub songs: &'a [usize],
    /// The place of the one that plays.
    pub current: usize,
}

impl<'a> Chosen<'a> {
    fn plays(&self) -> bool {
        self.songs == [self.current]
    }

    fn ids(&self) -> Vec<String> {
        self.songs.iter().map(|&i| self.tracks[i].id.clone()).collect()
    }

    /// Those of them that are in the library.
    fn known(&self) -> Vec<(&'a QueueTrack, Named)> {
        self.songs.iter().filter_map(|&i| Some((&self.tracks[i], self.tracks[i].named()?))).collect()
    }

    /// Up and down: together to the other side of the neighbour, unless that is the song that plays.
    fn moves(&self) -> (Option<QueueEvent>, Option<QueueEvent>) {
        let (Some(&first), Some(&last)) = (self.songs.iter().min(), self.songs.iter().max()) else {
            return (None, None);
        };
        let to = |gap| QueueEvent::Move(self.ids(), gap);
        let up = (!self.plays() && first > 0 && first - 1 != self.current).then(|| to(first - 1));
        let down = !self.plays() && last + 1 < self.tracks.len() && last + 1 != self.current;
        (up, down.then(|| to(last + 2)))
    }
}

/// What the user does to the `chosen` songs by key or menu. Also returns whether their menu is open, which opens at
/// `place` by the keyboard.
pub fn actions(
    ui: &mut Ui<'_>,
    (table, place): (&Response, Rect),
    chosen: Chosen<'_>,
    keys: &MoveKeys,
    known: Known<'_>,
) -> (Option<QueueEvent>, bool) {
    let (up, down) = chosen.moves();
    let mut event = match keys.pressed {
        Some(Direction::Up) => up,
        Some(Direction::Down) => down,
        None => None,
    };
    if !chosen.plays() && ui.key_pressed_on(table, Key::Delete) {
        event = Some(QueueEvent::Remove(chosen.ids()));
    }
    let spot = Spot { target: table, keys: table, place };
    let shown = menu_on(ui, spot, || queue_menu(chosen, known));
    (shown.event.or(event), shown.open)
}

/// The bar for several of them, or for one that was marked.
pub fn queue_bar(ui: &mut Ui<'_>, chosen: Chosen<'_>, known: Known<'_>) -> Option<Barred<QueueEvent>> {
    let songs = chosen.known().into_iter().map(|(_, song)| song).collect::<Vec<_>>();
    selection_bar(ui, &count_tracks(chosen.songs.len()), |ui| {
        let next = ui.button("Play next").icon(IconName::ListOrdered).primary().clicked();
        let add = add_button(ui, known.playlists, !songs.is_empty());
        let remove = remove_button(ui, "Remove from Up next", true);
        let add = add.map(|action| QueueEvent::Songs(songs, action));
        let remove = remove.then(|| QueueEvent::Remove(chosen.ids()));
        next.then(|| QueueEvent::Next(chosen.ids())).or(add).or(remove)
    })
}

/// The menu of the `chosen` songs.
pub fn queue_menu(chosen: Chosen<'_>, known: Known<'_>) -> Menu<QueueEvent> {
    let plays = chosen.plays();
    let (up, down) = chosen.moves();
    let mut menu = Menu::default();
    if let [i] = chosen.songs {
        let now = QueueEvent::Jump(chosen.tracks[*i].id.clone());
        menu.item("Play now", now).icon(IconName::Play).when(!plays);
    }
    let (can_up, can_down) = (up.is_some(), down.is_some());
    menu.item("Move up", up.unwrap_or(QueueEvent::Clear)).key(Command::MoveUp).when(can_up);
    menu.item("Move down", down.unwrap_or(QueueEvent::Clear)).key(Command::MoveDown).when(can_down);
    let remove = match chosen.songs.len() {
        1 => "Remove from Up next".to_owned(),
        count => format!("Remove {} from Up next", count_tracks(count)),
    };
    menu.item(remove, QueueEvent::Remove(chosen.ids())).icon(IconName::Close).when(!plays);
    menu.line();
    menu.append(song_items(chosen, known));
    menu
}

/// What can be done with them as songs of the library, as far as they are some.
///
/// They are played and moved as entries of this list: only the one that plays now can come next once more.
fn song_items(chosen: Chosen<'_>, known: Known<'_>) -> Menu<QueueEvent> {
    let (tracks, songs): (Vec<_>, Vec<_>) = chosen.known().into_iter().unzip();
    let Some(first) = tracks.first() else { return Menu::default() };
    let liked = songs.iter().all(|song| known.likes.has(&song.file));
    let lyrics = songs.iter().any(|song| known.lyrics.wanted(&song.file));
    let menu = match songs.len() {
        1 => SongMenu::one(&first.artist, &first.artists, liked, known.playlists),
        count => SongMenu { count, ..SongMenu::one("", &[], liked, known.playlists) },
    };
    let menu = SongMenu { current: true, lyrics, ..menu }.menu();
    menu.map(&|action| match action {
        SongAction::PlayNext if !chosen.plays() => QueueEvent::Next(chosen.ids()),
        action => QueueEvent::Songs(songs.clone(), action),
    })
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
            let (table, songs) = ((&table, table.rect()), [self.song]);
            let chosen = Chosen { tracks: &tracks, songs: &songs, current: 1 };
            self.event = actions(ui, table, chosen, &keys, known).0;
        }
    }

    #[test]
    fn keys_move_a_song_but_not_past_the_one_that_plays() {
        let press = |song, direction| Harness::new(Pressed { song, direction, event: None }).app.event;
        let to = |id: &str, gap| Some(QueueEvent::Move(vec![id.into()], gap));
        assert_eq!(press(3, Direction::Up), to("d", 2));
        assert_eq!(press(2, Direction::Down), to("c", 4));
        assert_eq!(press(2, Direction::Up), None);
        assert_eq!(press(3, Direction::Down), None);
        assert_eq!(press(0, Direction::Down), None);
        assert_eq!(press(1, Direction::Down), None);
    }

    #[test]
    fn several_move_together_past_their_neighbours() {
        let tracks =
            ["a", "b", "c", "d", "e"].map(|id| QueueTrack { id: id.into(), ..QueueTrack::default() });
        let moves = |songs: &[usize]| {
            let gap = |event| match event {
                Some(QueueEvent::Move(_, gap)) => Some(gap),
                _ => None,
            };
            let (up, down) = Chosen { tracks: &tracks, songs, current: 0 }.moves();
            (gap(up), gap(down))
        };
        assert_eq!(moves(&[2, 3]), (Some(1), Some(5)));
        assert_eq!(moves(&[1, 4]), (None, None));
    }
}
