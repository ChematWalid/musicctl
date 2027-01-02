//! Several songs of what plays next at once.

use cpui::{Key, Shortcut};

use super::dragging::{carry, target};
use super::features::{answer, until_called};
use super::player::{open_queue, queue, start_playing};
use super::*;

/// The song that plays is in row 1, and "Three" in 3; rows 0, 2 and 4 are headings. "Four" to "Seven" follow.
fn up_next() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start_playing(json!({}));
    harness.resize(1366, 768);
    open_queue(&client, &mut harness, queue(&["One", "Two", "Three", "Four", "Five", "Six", "Seven"], 1));
    harness.settle();
    (client, harness)
}

fn click(harness: &mut Harness<Gui>, row: usize) {
    harness.click_at(harness.all(Role::Row)[row].center());
    harness.settle();
}

fn with_shift(harness: &mut Harness<Gui>, row: usize) {
    harness.hold_shift(true);
    click(harness, row);
    harness.hold_shift(false);
    harness.settle();
}

fn with_ctrl(harness: &mut Harness<Gui>, row: usize) {
    harness.hold_command(true);
    click(harness, row);
    harness.hold_command(false);
    harness.settle();
}

#[test]
fn a_range_goes_over_headings_and_one_undo_takes_its_removal_back() {
    let (client, mut harness) = up_next();
    click(&mut harness, 3);
    assert!(!shows(&harness, "selected"), "one that is clicked has no bar");
    with_shift(&mut harness, 6);
    assert!(shows(&harness, "3 songs selected"));
    picture(&harness, "queue-selected");
    calls(&client);
    harness.key(Key::Delete);
    assert_eq!(
        until_called(&client, &mut harness, "player queue remove")[0],
        "player queue remove 7-3 7-4 7-5"
    );
    wait(&mut harness, |gui| gui.queue.is_settled());
    assert!(shows(&harness, "Removed 3 songs from Up next"));
    harness.click(Role::Button, "Undo");
    assert_eq!(until_called(&client, &mut harness, "player queue undo")[0], "player queue undo");
}

#[test]
fn the_bar_plays_them_next_adds_and_removes_them() {
    let (client, mut harness) = up_next();
    click(&mut harness, 5);
    with_ctrl(&mut harness, 7);
    assert!(shows(&harness, "2 songs selected"));
    calls(&client);
    harness.click(Role::Button, "Play next");
    assert_eq!(until_called(&client, &mut harness, "player queue move")[0], "player queue move 7-4 7-6 3");
    wait(&mut harness, |gui| gui.queue.is_settled());
    harness.settle();
    harness.click(Role::Button, "Add to…");
    harness.settle();
    harness.click(Role::MenuItem, "Other");
    let line = until_called(&client, &mut harness, "query").pop().unwrap();
    assert_eq!(line, r#"query -- files -- "Four.mp3" "Six.mp3" | add -- "Other""#);
    wait(&mut harness, idle);
    harness.click(Role::Button, "Remove");
    assert_eq!(until_called(&client, &mut harness, "player queue remove")[0], "player queue remove 7-4 7-6");
}

#[test]
fn all_are_those_that_come_and_escape_selects_none() {
    let (client, mut harness) = up_next();
    click(&mut harness, 1);
    assert!(harness.app.queue.selection.is_empty(), "the one that plays");
    harness.key(Key::Delete);
    assert!(calls(&client).iter().all(|line| !line.contains("remove")));
    harness.shortcut(Shortcut::command('a'));
    harness.settle();
    assert!(shows(&harness, "5 songs selected"));
    harness.key(Key::Escape);
    harness.settle();
    assert!(!shows(&harness, "selected") && harness.app.page == Page::Playing);
}

#[test]
fn several_are_dragged_together_within_the_list_and_out_of_it() {
    for out in [false, true] {
        let (client, mut harness) = up_next();
        click(&mut harness, 7);
        with_ctrl(&mut harness, 8);
        let from = harness.all(Role::Row)[7].center();
        let over = harness.all(Role::Row)[5].rect();
        let to = if out { target(&harness, "Other") } else { (from.0, over.y + 4.0) };
        calls(&client);
        carry(&mut harness, from, to);
        assert!(shows(&harness, "2 songs"));
        harness.release_at(to);
        let (command, line) = if out {
            ("query", r#"query -- files -- "Six.mp3" "Seven.mp3" | add -- "Other""#)
        } else {
            ("player queue move", "player queue move 7-6 7-7 4")
        };
        assert!(until_called(&client, &mut harness, command).contains(&line.to_owned()));
    }
}

#[test]
fn the_selection_stays_on_its_songs_when_the_queue_changes() {
    let (client, mut harness) = up_next();
    click(&mut harness, 6);
    with_ctrl(&mut harness, 7);
    let mut list = queue(&["Zero", "One", "Two", "Three", "Four", "Five", "Six"], 2);
    for i in 0..7 {
        list[i]["id"] = format!("7-{i}").into();
    }
    answer(&client, "player queue", list);
    harness.app.queue.tracks.reload();
    wait(&mut harness, |gui| gui.queue.is_settled());
    harness.settle();
    calls(&client);
    harness.key(Key::Delete);
    assert_eq!(until_called(&client, &mut harness, "player queue remove")[0], "player queue remove 7-5 7-6");
}
