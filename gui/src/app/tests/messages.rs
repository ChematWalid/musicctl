//! A message takes room below the page, and covers nothing of it.

use super::features::{answer, until};
use super::*;
use crate::nav::Command;
use crate::state::message::message;

const SIZES: [(u32, u32); 2] = [(1200, 760), (900, 480)];
const SONGS: usize = 40;
const WHY: &str = "The library is locked: something else is changing it. Try again in a moment.";

/// "Mix" with more songs than there is room for, scrolled to the last one.
fn at_the_end(size: (u32, u32)) -> Harness<Gui> {
    let (client, mut harness) = start();
    let song = |i: usize| {
        json!({"index": i + 1, "label": format!("A - Song {i}"), "artist": "A", "title": format!("Song {i}"),
               "album": "The Album", "file": format!("Song {i}.mp3"), "duration": 60})
    };
    answer(&client, "list -- Mix", (0..SONGS).map(song).collect());
    harness.resize(size.0, size.1);
    harness.app.shared.stale = true;
    wait(&mut harness, |gui| idle(gui) && gui.browse.shown().len() == SONGS);
    harness
}

fn scroll_to_the_end(harness: &mut Harness<Gui>) {
    let middle = harness.all(Role::Row)[1].center();
    (0..10).for_each(|_| drop(harness.scroll_at(middle, 0.0, 1000.0)));
    harness.settle();
}

fn say(harness: &mut Harness<Gui>, stays: bool) {
    harness.app.shared.send(Box::new(move |model, ui| {
        if stays {
            model.shared.error = Some(WHY.into());
        } else {
            model.shared.changed(ui, "Mix", "Shuffled Mix");
        }
    }));
    until(harness, if stays { WHY } else { "Shuffled Mix" });
    harness.settle();
}

fn close(harness: &Harness<Gui>) -> cpui::Rect {
    harness.get(Role::Button, "Close the message").rect()
}

#[test]
fn the_last_row_is_read_and_pressed_while_there_is_a_message() {
    for (size, stays) in SIZES.into_iter().flat_map(|size| [(size, false), (size, true)]) {
        let mut harness = at_the_end(size);
        say(&mut harness, stays);
        scroll_to_the_end(&mut harness);
        for (name, theme) in [
            ("light", crate::theme::light(Default::default())),
            ("dark", crate::theme::dark(Default::default())),
        ] {
            harness.ctx.set_theme(theme);
            harness.settle();
            picture(&harness, &format!("message-{}-{stays}-{name}", size.0));
        }
        let row = harness.all(Role::Row).last().unwrap().rect();
        assert!(row.bottom() <= close(&harness).y, "{size:?} {stays}: {row:?}");
        harness.click_at((row.x + row.w / 3.0, row.y + row.h / 2.0));
        harness.settle();
        assert!(harness.app.browse.selection.contains(&(SONGS - 1)), "{size:?} {stays}");
    }
}

#[test]
fn a_message_that_stays_shows_how_it_is_closed_without_the_pointer() {
    for size in SIZES {
        let mut harness = at_the_end(size);
        harness.move_to((1.0, 1.0));
        say(&mut harness, true);
        harness.advance(Duration::from_secs(60));
        harness.settle();
        let cross = close(&harness);
        let shot = harness.snapshot();
        let scale = shot.width as f32 / size.0 as f32;
        let line = ((cross.y + cross.h / 2.0) * scale) as usize * shot.width as usize;
        let across = (cross.x * scale) as usize..(cross.right() * scale) as usize;
        let pixels = &shot.pixels[line + across.start..line + across.end];
        assert!(pixels.iter().any(|pixel| *pixel != pixels[0]), "{size:?}: its cross is drawn");
        harness.click_at((cross.x + cross.w / 2.0, cross.y + cross.h / 2.0));
        harness.settle();
        assert!(!shows(&harness, WHY), "{size:?}");
    }
}

#[test]
fn a_message_goes_by_itself_but_not_under_the_pointer() {
    let mut harness = at_the_end(SIZES[0]);
    say(&mut harness, false);
    let cross = close(&harness);
    harness.move_to((cross.x - 200.0, cross.y + cross.h / 2.0));
    for _ in 0..4 {
        harness.advance(Duration::from_secs(5));
        harness.frame();
    }
    assert!(shows(&harness, "Shuffled Mix"));
    harness.move_to((600.0, 300.0));
    harness.advance(Duration::from_secs(9));
    harness.settle();
    assert!(!shows(&harness, "Shuffled Mix"));
}

/// CPUI tells a screen reader only of its own toasts.
#[test]
fn a_message_is_read_out_and_its_toast_is_not_seen() {
    let mut harness = at_the_end(SIZES[0]);
    say(&mut harness, true);
    let said: Vec<_> =
        harness.all(Role::Status).into_iter().filter(|it| it.name() == Some("That did not work")).collect();
    let [toast] = said.iter().filter(|it| it.node.live().is_some()).collect::<Vec<_>>()[..] else {
        panic!("not read out")
    };
    assert!(toast.rect().x >= SIZES[0].0 as f32);
}

fn numbered(harness: &mut Harness<Gui>, count: usize) {
    harness.app.shared.send(Box::new(move |_, ui| {
        for i in 1..=count {
            message(ui, format!("Message {i}")).action("Undo", Command::Undo);
        }
    }));
    harness.frame();
    harness.frame();
}

fn seen(harness: &Harness<Gui>) -> Vec<usize> {
    (1..=6).filter(|i| shows(harness, &format!("Message {i}"))).collect()
}

/// What a screen reader is told now.
fn said(harness: &Harness<Gui>) -> std::collections::BTreeSet<String> {
    let toasts = harness.all(Role::Status).into_iter().filter(|it| it.node.live().is_some());
    toasts.filter_map(|it| it.name().map(str::to_owned)).collect()
}

/// Lets the time of those that are seen run out.
fn let_go(harness: &mut Harness<Gui>) {
    harness.advance(Duration::from_secs(9));
    harness.settle();
}

#[test]
fn every_one_of_many_messages_is_seen_and_read_out() {
    let (_, mut harness) = start();
    numbered(&mut harness, 6);
    for pair in [[5, 6], [3, 4], [1, 2]] {
        assert_eq!(seen(&harness), pair);
        let said = said(&harness);
        assert!(pair.iter().all(|i| said.contains(&format!("Message {i}"))), "{pair:?}: {said:?}");
        harness.advance(Duration::from_millis(8200));
        harness.frame();
        harness.frame();
    }
    assert!(seen(&harness).is_empty());
}

#[test]
fn the_time_of_a_message_stands_still_behind_a_dialog() {
    let (_, mut harness) = start();
    numbered(&mut harness, 1);
    harness.app.shared.send(Box::new(|model, ui| model.shared.ask(ui, "Really?", "", "Yes", |_, _| {})));
    harness.settle();
    let_go(&mut harness);
    let_go(&mut harness);
    harness.click(Role::Button, "Cancel");
    harness.settle();
    assert_eq!(seen(&harness), [1]);
    harness.get(Role::Button, "Undo");
    let_go(&mut harness);
    assert!(seen(&harness).is_empty());
}

#[test]
fn a_low_window_shows_one_message_at_a_time() {
    let mut harness = at_the_end(SIZES[1]);
    numbered(&mut harness, 2);
    assert_eq!(seen(&harness), [2]);
    picture(&harness, "message-one-of-two-in-a-low-window");
    let_go(&mut harness);
    assert_eq!(seen(&harness), [1]);
}
