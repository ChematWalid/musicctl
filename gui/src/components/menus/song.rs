//! The menu of one or several songs.

use cpui::IconName;

use super::Menu;
use super::targets::target_menu;
use crate::components::like_button::like_name;
use crate::components::link_text::{Words, album_words, artist_words};
use crate::nav::Command;
use crate::state::asked::SongAction;
use crate::state::library::{Playlist, Source, Track};
use crate::state::lyrics_form::EDIT;
use crate::state::playlists::Target;
use crate::text::count_tracks;

const ADD_TO: &str = "Add to";

/// What decides what can be done with some songs.
pub struct SongMenu<'a> {
    pub count: usize,
    /// Whether all of them are liked.
    pub liked: bool,
    /// Whether their files are there.
    pub ready: bool,
    /// They are in a list that goes on after one of them.
    pub in_list: bool,
    /// It is in the player now: there is nothing to play.
    pub current: bool,
    /// The pages of the artists and the album, for one song.
    pub artists: Vec<Source>,
    pub album: Option<Source>,
    /// A playlist is being changed.
    pub locked: bool,
    /// Whether there may be lyrics to look for.
    pub lyrics: bool,
    /// Those that songs can be added to.
    pub playlists: &'a [Playlist],
}

impl<'a> SongMenu<'a> {
    /// For one song of the library, of which `artist` is known, and more where a list has read it.
    pub fn one(artist: &str, artists: &[String], liked: bool, playlists: &'a [Playlist]) -> SongMenu<'a> {
        SongMenu {
            count: 1,
            liked,
            ready: true,
            in_list: false,
            current: false,
            artists: pages(artist_words(artist, artists)),
            album: None,
            locked: false,
            lyrics: true,
            playlists,
        }
    }

    /// For the songs `tracks` of a list.
    pub fn of(tracks: &[&Track], liked: bool, playlists: &'a [Playlist]) -> SongMenu<'a> {
        let one = match tracks {
            [track] if track.is_there() => Some(*track),
            _ => None,
        };
        SongMenu {
            count: tracks.len(),
            ready: tracks.iter().any(|track| track.is_there()),
            in_list: true,
            album: one.and_then(|t| pages(album_words(&t.album, &t.album_artist)).pop()),
            artists: one.map_or(Vec::new(), |t| pages(artist_words(&t.artist, &t.artists))),
            ..SongMenu::one("", &[], liked, playlists)
        }
    }

    pub fn with_album(self, album: &str, album_artist: &str) -> SongMenu<'a> {
        SongMenu { album: pages(album_words(album, album_artist)).pop(), ..self }
    }

    /// Its items: at most a play group, one for where they belong, the pages, and the file.
    pub fn menu(&self) -> Menu<SongAction> {
        let mut menu = Menu::default();
        let one = self.count == 1;
        let play = if one { "Play".to_owned() } else { format!("Play {}", count_tracks(self.count)) };
        if !self.current {
            menu.item(play, SongAction::Play).icon(IconName::Play).when(self.ready);
        }
        if one && self.in_list {
            menu.item("Play only this", SongAction::PlayOnly).when(self.ready);
        }
        queue_items(&mut menu, self.ready);
        menu.line();
        menu.more(ADD_TO, add_menu(self.playlists)).icon(IconName::Plus).when(!self.locked && self.ready);
        menu.item(like_name(self.liked), SongAction::Like(!self.liked)).icon(IconName::Heart);
        menu.line();
        self.pages(&mut menu);
        if one {
            menu.item("Find similar songs", SongAction::Similar).icon(IconName::Sparkle);
        }
        if self.lyrics {
            let fetch = if one {
                "Fetch lyrics".to_owned()
            } else {
                format!("Fetch lyrics for {}", count_tracks(self.count))
            };
            menu.item(fetch, SongAction::FetchLyrics).icon(IconName::Mic).when(self.ready);
        }
        menu.line();
        menu.item("Copy artist and title", SongAction::Copy).icon(IconName::Copy);
        if one {
            menu.item("Show in folder", SongAction::Reveal).icon(IconName::Folder).when(self.ready);
            let ready = self.ready && !self.locked;
            menu.item("Edit tags…", SongAction::EditTags).icon(IconName::Edit).when(ready);
            menu.item(EDIT, SongAction::EditLyrics).icon(IconName::Edit).when(ready);
        }
        menu
    }

    fn pages(&self, menu: &mut Menu<SongAction>) {
        match self.artists.as_slice() {
            [] => {}
            [artist] => {
                menu.item("Go to artist", SongAction::Open(artist.clone()));
            }
            several => {
                let mut artists = Menu::default();
                for artist in several {
                    artists.item(artist.title(), SongAction::Open(artist.clone()));
                }
                menu.more("Go to artist", artists);
            }
        }
        if let Some(album) = &self.album {
            menu.item("Go to album", SongAction::Open(album.clone()));
        }
    }
}

/// What plays later; the same for songs and for all that has some.
pub(super) fn queue_items(menu: &mut Menu<SongAction>, ready: bool) {
    menu.item("Play next", SongAction::PlayNext).icon(IconName::ListOrdered).when(ready);
    menu.item("Add to the queue", SongAction::Queue).when(ready);
}

fn pages(words: Vec<Words>) -> Vec<Source> {
    words.into_iter().filter_map(|words| words.to).collect()
}

/// The playlists that songs can be added to, and the way to choose the place there.
pub fn add_menu<'a>(playlists: impl IntoIterator<Item = &'a Playlist>) -> Menu<SongAction> {
    let mut menu = target_menu(playlists).map(&SongAction::Add);
    menu.second("Choose the place…", SongAction::AddAt);
    menu
}

/// What an artist or an album can be asked for; `source` is which one, by `artist`.
pub fn collection_menu(source: &Source, artist: &str, playlists: &[Playlist]) -> Menu<SongAction> {
    let mut menu = Menu::default();
    menu.item("Play", SongAction::Play).icon(IconName::Play);
    menu.item("Shuffle", SongAction::Shuffle).icon(IconName::Shuffle);
    queue_items(&mut menu, true);
    menu.more(ADD_TO, add_menu(playlists)).icon(IconName::Plus);
    menu.line();
    menu.item("Open", SongAction::Open(source.clone()));
    if !artist.is_empty() {
        menu.item("Go to artist", SongAction::Open(Source::Artist(artist.to_owned())));
    }
    menu
}

/// What there is besides for songs in a list that can be changed.
pub struct InPlaylist<'a> {
    /// Its name and all playlists, if songs can be moved to another one.
    pub own: Option<(&'a str, &'a [Playlist])>,
    /// Whether one of them is pinned.
    pub pinned: bool,
    /// Whether the order can change now.
    pub sortable: bool,
    /// Where "up" and "down" put them; `None` at the ends.
    pub gaps: (Option<usize>, Option<usize>),
    /// Number of songs in the list.
    pub shown: usize,
}

/// What is asked of songs in their playlist.
#[derive(Clone, Debug, PartialEq)]
pub enum EntryAction {
    /// Before this row, counted from 0.
    Move(usize),
    /// To a position that the user types.
    MoveTo,
    /// To another playlist.
    MoveInto(Target),
    Unpin,
    Remove,
}

impl InPlaylist<'_> {
    /// Adds its items to `menu`; they are greyed while `locked`.
    pub fn add_to<E>(&self, menu: &mut Menu<E>, locked: bool, to: &impl Fn(EntryAction) -> E) {
        if let Some((own, all)) = self.own {
            let others = target_menu(all.iter().filter(|playlist| playlist.name != own));
            let item =
                menu.more_below(ADD_TO, "Move to", others.map(&|target| to(EntryAction::MoveInto(target))));
            if let Some(item) = item {
                item.when(!locked);
            }
        }
        menu.line();
        if self.sortable {
            menu.more("Move", self.moves().map(to)).when(!locked);
        }
        if self.pinned {
            menu.item("Let a sync remove it", to(EntryAction::Unpin)).icon(IconName::PinOff);
        }
        menu.item("Remove", to(EntryAction::Remove))
            .icon(IconName::Trash)
            .danger()
            .when(!locked)
            .key(Command::Remove);
    }

    fn moves(&self) -> Menu<EntryAction> {
        let mut menu = Menu::default();
        let (up, down) = self.gaps;
        let to = |gap: Option<usize>| EntryAction::Move(gap.unwrap_or_default());
        menu.item("Move to the start", to(Some(0))).when(up.is_some());
        menu.item("Move up", to(up)).when(up.is_some()).key(Command::MoveUp);
        menu.item("Move down", to(down)).when(down.is_some()).key(Command::MoveDown);
        menu.item("Move to the end", to(Some(self.shown))).when(down.is_some());
        menu.item("Move to position…", EntryAction::MoveTo);
        menu
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::args;

    #[test]
    fn a_song_has_the_same_items_everywhere() {
        let one = SongMenu::one("A", &[], false, &[]);
        let targets = "Add to > [New playlist…, Choose the place…, -]";
        assert_eq!(
            one.menu().outline(),
            format!(
                "Play, Play next, Add to the queue, -, {targets}, Like, -, Go to artist, Find similar songs, Fetch lyrics, -, \
                 Copy artist and title, Show in folder, Edit tags…, Edit lyrics…"
            )
        );
        let known = SongMenu { lyrics: false, ..one }.menu().outline();
        assert!(!known.contains("Fetch lyrics"), "{known}");
        let track = Track {
            file: "a.mp3".into(),
            artist: "A, B".into(),
            artists: args!["A", "B"],
            album: "X".into(),
            ..Track::default()
        };
        let listed = SongMenu::of(&[&track], true, &[]).menu().outline();
        for part in ["Play only this", "Remove from Liked", "Go to artist > [A, B]", "Go to album"] {
            assert!(listed.contains(part), "{part} in {listed}");
        }
    }

    #[test]
    fn several_songs_say_how_many_and_what_is_gone_cannot_play() {
        let there = Track { file: "b.mp3".into(), ..Track::default() };
        let gone = Track { missing: true, artist: "A".into(), ..there.clone() };
        let several = SongMenu::of(&[&gone, &there], false, &[]).menu().outline();
        assert!(several.starts_with("Play 2 songs, Play next,") && !several.contains("Go to"), "{several}");
        let alone = SongMenu::of(&[&gone], false, &[]).menu().outline();
        assert!(alone.starts_with("(Play), (Play only this), (Play next)"), "{alone}");
        assert!(
            alone.ends_with("(Show in folder), (Edit tags…), (Edit lyrics…)") && !alone.contains("Go to"),
            "{alone}"
        );
    }

    #[test]
    fn entries_of_a_playlist_move_and_go_away() {
        let entry = InPlaylist { own: None, pinned: true, sortable: true, gaps: (None, Some(3)), shown: 4 };
        let mut menu = Menu::default();
        entry.add_to(&mut menu, false, &|action| action);
        let moves = "(Move to the start), (Move up), Move down, Move to the end, Move to position…";
        assert_eq!(menu.outline(), format!("Move > [{moves}], Let a sync remove it, Remove"));
    }

    #[test]
    fn entries_move_to_every_playlist_but_their_own() {
        let list = |name: &str| Playlist { name: name.into(), ..Playlist::default() };
        let all = [list("Gym"), list("Mix")];
        let mut menu = SongMenu::one("A", &[], false, &all).menu().map(&|_| EntryAction::Remove);
        let entry = InPlaylist {
            own: Some(("Mix", &all)),
            pinned: false,
            sortable: false,
            gaps: (None, None),
            shown: 1,
        };
        entry.add_to(&mut menu, false, &|action| action);
        let targets = "Add to > [New playlist…, Choose the place…, -, Gym, Mix], Move to > [New playlist…, -, Gym], Like";
        assert!(menu.outline().contains(targets), "{}", menu.outline());
    }
}
