//! Songs are carried with the pointer, over the places where things are drawn.

use cpui::Key;

use super::features::{answer, until_called};
use super::*;

pub type Point = (f32, f32);

fn row(harness: &Harness<Gui>, i: usize) -> Point {
    harness.all(Role::Row)[i].center()
}

/// Presses at `from` and moves to `to` in several steps, as a hand does.
pub fn carry(harness: &mut Harness<Gui>, from: Point, to: Point) {
    harness.move_to(from);
    harness.press_at(from);
    for step in 1..=8 {
        let part = step as f32 / 8.0;
        harness.move_to((from.0 + (to.0 - from.0) * part, from.1 + (to.1 - from.1) * part));
    }
    harness.frame();
}

fn drop_at(client: &Fake, harness: &mut Harness<Gui>, from: Point, to: Point) -> Vec<String> {
    calls(client);
    carry(harness, from, to);
    harness.release_at(to);
    until_called(client, harness, "query")
}

/// Nothing was asked for, and nothing hangs on the pointer.
fn nothing_happens(client: &Fake, harness: &mut Harness<Gui>) {
    std::thread::sleep(Duration::from_millis(60));
    harness.settle();
    assert!(harness.app.shared.dragged.is_none());
    assert!(calls(client).is_empty());
}

/// The way to `playlist` in the sidebar.
pub fn target(harness: &Harness<Gui>, playlist: &str) -> Point {
    harness.get(Role::Link, playlist).center()
}

#[test]
fn a_song_is_dropped_on_a_playlist_and_can_be_taken_back() {
    let (client, mut harness) = start();
    let result = json!({"tracks": [], "actions": [{"action": "add", "added": 2, "skipped": 1}]});
    answer(&client, "query -- list", result);
    harness.app.browse.selection = [0].into();
    let (from, to) = (row(&harness, 1), target(&harness, "Other"));
    carry(&mut harness, from, to);
    assert!(shows(&harness, "Add to Other"));
    assert_eq!(harness.app.browse.selection.len(), 1, "carrying selects nothing");
    let lines = drop_at(&client, &mut harness, from, to);
    assert!(lines[0].contains("Two") && !lines[0].contains("One"), "{lines:?}");
    assert!(lines[0].ends_with(r#"| add -- "Other""#), "{lines:?}");
    wait(&mut harness, idle);
    assert!(shows(&harness, "2 added, 1 was there already"));
    assert!(harness.app.shared.undo.is_some());
}

#[test]
fn the_selected_songs_go_together() {
    let (client, mut harness) = start();
    harness.app.browse.selection = [0, 1].into();
    harness.frame();
    let (from, to) = (row(&harness, 1), target(&harness, "Other"));
    carry(&mut harness, from, to);
    assert!(shows(&harness, "2 songs"));
    harness.release_at(to);
    let lines = until_called(&client, &mut harness, "query");
    assert!(lines[0].contains("One") && lines[0].contains("Two"), "{lines:?}");
}

/// A hand that shakes a little clicks.
#[test]
fn escape_the_own_playlist_and_a_place_that_takes_nothing_change_nothing() {
    let (client, mut harness) = start();
    let (from, other, own) = (row(&harness, 1), target(&harness, "Other"), target(&harness, "Mix"));
    calls(&client);
    carry(&mut harness, from, other);
    harness.key(Key::Escape);
    assert!(!shows(&harness, "Add to Other"));
    harness.release_at(other);
    nothing_happens(&client, &mut harness);
    for to in [own, (700.0, 30.0)] {
        carry(&mut harness, from, to);
        harness.release_at(to);
        nothing_happens(&client, &mut harness);
    }
    assert!(harness.app.browse.source == Source::Playlist("Mix".into()), "no click either");
    harness.press_at(from);
    harness.release_at((from.0 + 2.0, from.1 + 1.0));
    harness.settle();
    assert!(harness.app.browse.selection.iter().eq([&1]));
}

#[test]
fn a_playlist_that_a_rule_fills_says_why_it_takes_nothing() {
    let (client, mut harness) = start();
    let lists = harness.app.shared.playlists.value.as_mut().unwrap();
    lists[1].kind = crate::state::library::Kind::Smart;
    harness.frame();
    let (from, to) = (row(&harness, 1), target(&harness, "Other"));
    calls(&client);
    carry(&mut harness, from, to);
    assert!(shows(&harness, "Its rule fills this playlist"));
    harness.release_at(to);
    nothing_happens(&client, &mut harness);
}

#[test]
fn the_plus_makes_a_new_playlist_of_them() {
    let (client, mut harness) = start();
    let (from, to) = (row(&harness, 1), harness.get(Role::Button, "New or import").center());
    calls(&client);
    carry(&mut harness, from, to);
    assert!(shows(&harness, "Add to a new playlist"));
    harness.release_at(to);
    harness.settle();
    harness.type_text("Fresh");
    harness.settle();
    harness.click(Role::Button, "Create");
    let lines = until_called(&client, &mut harness, "query");
    assert!(lines[0].ends_with(r#"| add -- "Fresh""#), "{lines:?}");
}

#[test]
fn the_rail_takes_songs_and_opens_when_they_wait_on_it() {
    let (client, mut harness) = start();
    harness.app.window.state.sidebar.collapsed = true;
    harness.settle();
    let (from, to) = (row(&harness, 1), target(&harness, "Other"));
    assert!(to.0 < 60.0, "in the rail: {to:?}");
    let lines = drop_at(&client, &mut harness, from, to);
    assert!(lines[0].ends_with(r#"| add -- "Other""#), "{lines:?}");
    wait(&mut harness, idle);
    calls(&client);
    let from = row(&harness, 1);
    carry(&mut harness, from, to);
    for _ in 0..8 {
        harness.advance(Duration::from_millis(200));
    }
    let wide = harness.get(Role::Link, "Other").rect();
    assert!(wide.w > 100.0, "{wide:?}");
    let to = target(&harness, "Other");
    harness.move_to(to);
    harness.release_at(to);
    until_called(&client, &mut harness, "query");
    harness.settle();
    assert!(harness.get(Role::Link, "Other").rect().w < 100.0, "it is narrow again");
}

#[test]
fn songs_that_wait_on_playlists_open_that_page_and_drop_on_a_card() {
    for table in [false, true] {
        let (client, mut harness) = start();
        if table {
            harness.app.overview.look.view = crate::state::overview::View::Table;
        }
        let (from, to) = (row(&harness, 1), target(&harness, "Playlists"));
        carry(&mut harness, from, to);
        for _ in 0..5 {
            harness.advance(Duration::from_millis(200));
        }
        assert!(harness.app.page == Page::Playlists);
        let on_page = |harness: &Harness<Gui>| {
            let roles = [Role::Button, Role::Label];
            let all = roles.into_iter().flat_map(|role| harness.all(role)).collect::<Vec<_>>();
            let found = all
                .into_iter()
                .find(|it| [it.name(), it.node.value()].contains(&Some("Other")) && it.rect().x > 240.0);
            found.expect("the playlist on the page").center()
        };
        let to = on_page(&harness);
        harness.move_to(to);
        harness.frame();
        assert!(shows(&harness, "Add to Other"), "as a table: {table}");
        harness.release_at(to);
        let lines = until_called(&client, &mut harness, "query");
        let added = lines.last().unwrap();
        assert!(added.contains("Two") && added.ends_with(r#"| add -- "Other""#), "{lines:?}");
    }
}

#[test]
fn songs_are_dropped_on_what_plays_next() {
    let (client, mut harness) = start();
    let (from, to) = (row(&harness, 1), harness.get(Role::Button, "Up next").center());
    calls(&client);
    carry(&mut harness, from, to);
    assert!(shows(&harness, "Nothing is playing"));
    harness.release_at(to);
    nothing_happens(&client, &mut harness);
    client.say(
        json!({"type": "player", "player": "mpv", "state": "playing", "title": "One", "file": "One.mp3"}),
    );
    wait(&mut harness, |gui| gui.player.now.player.is_some());
    let lines = drop_at(&client, &mut harness, from, to);
    assert!(lines[0].contains("Two") && lines[0].contains("play --background --queue"), "{lines:?}");
}

#[test]
fn files_are_copied_after_a_question_and_playlists_imported() {
    let (client, mut harness) = start();
    let files = ["/music/a.mp3", "/music/b.flac"].map(std::path::PathBuf::from);
    calls(&client);
    harness.ctx.input.dropped = files.to_vec();
    harness.frame();
    harness.settle();
    assert!(shows(&harness, "Copy 2 files into your library?"));
    assert!(calls(&client).is_empty());
    harness.click(Role::Button, "Copy");
    let lines = until_called(&client, &mut harness, "import");
    assert_eq!(lines, ["import -- /music/a.mp3 /music/b.flac"]);
}

/// Shift counts when the song is let go, not when it is taken.
#[test]
fn shift_moves_to_another_playlist_and_one_undo_takes_both_back() {
    let (client, mut harness) = start();
    let moved =
        json!({"playlist": "Mix", "into": "Other", "moved": ["Two.mp3"], "changed": ["Mix", "Other"]});
    answer(&client, "playlist move", moved);
    let undone = json!({"undone": [{"playlist": "Mix", "tracks": 3}, {"playlist": "Other", "tracks": 0}]});
    answer(&client, "undo", undone);
    harness.app.browse.selection = [1, 2].into();
    harness.frame();
    let (from, to) = (row(&harness, 1), target(&harness, "Other"));
    calls(&client);
    carry(&mut harness, from, to);
    assert!(shows(&harness, "Add to Other") && shows(&harness, "Hold Shift to move"));
    picture(&harness, "drag-to-playlist");
    harness.hold_shift(true);
    harness.frame();
    assert!(shows(&harness, "Move to Other") && !shows(&harness, "Hold Shift"));
    harness.release_at(to);
    harness.hold_shift(false);
    let lines = until_called(&client, &mut harness, "playlist move");
    assert_eq!(lines, ["playlist move --into=Other -- Mix 2 3"]);
    wait(&mut harness, idle);
    assert!(shows(&harness, "Moved 2 songs from Mix to Other"));
    assert!(harness.app.browse.selection.is_empty());
    harness.click(Role::Button, "Undo");
    assert_eq!(until_called(&client, &mut harness, "undo"), ["undo -- Mix Other"]);
    wait(&mut harness, idle);
    assert!(shows(&harness, "Undid the last change of Mix and Other"));
}

#[test]
fn songs_of_the_library_are_only_added() {
    let (client, mut harness) = start();
    harness.app.browse.source = Source::Library;
    harness.app.shared.stale = true;
    wait(&mut harness, idle);
    harness.hold_shift(true);
    let (from, to) = (row(&harness, 1), target(&harness, "Other"));
    let lines = drop_at(&client, &mut harness, from, to);
    assert!(lines[0].ends_with(r#"| add -- "Other""#), "{lines:?}");
}

#[test]
fn the_menu_moves_songs_to_another_playlist() {
    let (client, mut harness) = start();
    choose(&mut harness, 1, "Move to");
    harness.settle();
    assert!(harness.find(Role::MenuItem, "Mix").is_none(), "its own");
    calls(&client);
    harness.click(Role::MenuItem, "Other");
    let lines = until_called(&client, &mut harness, "playlist move");
    assert_eq!(lines, ["playlist move --into=Other -- Mix 2"]);
}
