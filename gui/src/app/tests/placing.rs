//! Songs that go to a place of a playlist that is asked for.

use cpui::Key;

use super::dragging::{carry, target};
use super::features::{answer, until_called};
use super::*;

/// "Other" has three songs.
fn begin() -> (Arc<Fake>, Harness<Gui>) {
    let (client, harness) = start();
    let row =
        |index: usize, title: &str| json!({"index": index, "label": title, "file": format!("{title}.mp3")});
    answer(&client, "list -- Other", json!([row(1, "Sun"), row(2, "Moon"), row(3, "Moonlight")]));
    (client, harness)
}

/// Drops the selected songs on "Other" while Ctrl is held, and maybe Shift.
fn drop_and_ask(client: &Fake, harness: &mut Harness<Gui>, moves: bool) {
    harness.app.browse.selection = [0, 1].into();
    harness.frame();
    let (from, to) = (harness.all(Role::Row)[1].center(), target(harness, "Other"));
    carry(harness, from, to);
    assert!(shows(harness, "Ctrl to choose the place"), "the key has a name");
    calls(client);
    harness.hold_command(true);
    harness.hold_shift(moves);
    harness.frame();
    assert!(shows(harness, "You choose the place next"));
    harness.release_at(to);
    harness.hold_command(false);
    harness.hold_shift(false);
    wait(harness, |gui| gui.forms.place.songs.value.is_some());
    harness.settle();
    assert!(calls(client).is_empty(), "nothing is changed yet");
}

fn added(client: &Fake, harness: &mut Harness<Gui>) -> String {
    let line = until_called(client, harness, "query").remove(0);
    assert!(line.contains("One") && line.contains("Two"), "{line}");
    line.rsplit(" | ").next().unwrap().to_owned()
}

#[test]
fn ctrl_asks_for_the_place() {
    let (client, mut harness) = begin();
    drop_and_ask(&client, &mut harness, false);
    harness.click(Role::RadioButton, "At the bottom");
    harness.click(Role::Button, "Add");
    assert_eq!(added(&client, &mut harness), r#"add --at=end -- "Other""#);
    wait(&mut harness, idle);
    harness.settle();
    assert!(harness.find(Role::RadioButton, "At the bottom").is_none(), "it closed");
    drop_and_ask(&client, &mut harness, false);
    harness.click(Role::Button, "Add");
    assert_eq!(added(&client, &mut harness), r#"add --at=start -- "Other""#);
}

#[test]
fn a_song_to_go_behind_is_searched() {
    let (client, mut harness) = begin();
    drop_and_ask(&client, &mut harness, false);
    harness.click(Role::RadioButton, "Behind a song");
    harness.settle();
    assert!(harness.get(Role::Button, "Add").node.is_disabled(), "no song is chosen");
    harness.click(Role::ComboBox, "Behind which song");
    harness.settle();
    harness.type_text("light");
    harness.settle();
    harness.key(Key::Enter);
    harness.settle();
    picture(&harness, "place");
    harness.click(Role::Button, "Add");
    assert_eq!(added(&client, &mut harness), r#"add --at=4 -- "Other""#);
}

#[test]
fn with_shift_they_also_leave_their_playlist() {
    let (client, mut harness) = begin();
    drop_and_ask(&client, &mut harness, true);
    harness.click(Role::RadioButton, "At the bottom");
    harness.click(Role::Button, "Move");
    let lines = until_called(&client, &mut harness, "playlist move");
    assert_eq!(lines, ["playlist move --into=Other --at=end -- Mix 1 2"]);
}

#[test]
fn escape_and_cancel_change_nothing() {
    let (client, mut harness) = begin();
    for by_key in [true, false] {
        drop_and_ask(&client, &mut harness, by_key);
        if by_key {
            harness.key(Key::Escape);
        } else {
            harness.click(Role::Button, "Cancel");
        }
        harness.settle();
        assert!(harness.find(Role::RadioButton, "At the top").is_none());
        assert!(calls(&client).is_empty() && harness.app.shared.undo.is_none());
    }
}

#[test]
fn the_menu_asks_the_same_and_for_the_playlist() {
    let (client, mut harness) = begin();
    choose(&mut harness, 1, "Add to");
    harness.settle();
    harness.click(Role::MenuItem, "Choose the place…");
    harness.settle();
    assert!(harness.get(Role::Button, "Add").node.is_disabled(), "no playlist is chosen");
    harness.click(Role::ComboBox, "Playlist");
    harness.settle();
    harness.type_text("Oth");
    harness.settle();
    harness.key(Key::Enter);
    wait(&mut harness, |gui| gui.forms.place.songs.value.is_some());
    harness.settle();
    picture(&harness, "place-menu");
    harness.click(Role::Button, "Add");
    let line = until_called(&client, &mut harness, "query").pop().unwrap();
    assert!(line.contains("Two") && line.ends_with(r#"add --at=start -- "Other""#), "{line}");
}
