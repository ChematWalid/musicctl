//! A library of 20 000 songs stays quick to use.
//!
//! The limits are for slow machines without optimization, and far above what people should wait for: they find work
//! that grows with the library, not a small slowdown. The numbers are in the output, also when nothing fails.

use std::io::Write;

use super::features::answer;
use super::*;
use crate::state::sorting::{Order, SortKey};

const FEW: usize = 100;
const MANY: usize = 20_000;
const FRAMES: usize = 15;
const TO_READ: Duration = Duration::from_secs(20);
const TO_DRAW: Duration = Duration::from_millis(500);
const TO_SORT: Duration = Duration::from_secs(5);

/// The output of a test that passes is hidden, except for what goes to stderr by itself.
fn tell(what: &str, took: Duration) {
    let _ = writeln!(std::io::stderr(), "many songs: {what}: {:.1} ms", took.as_secs_f64() * 1e3);
}

fn songs(count: usize) -> Value {
    let row = |i: usize| {
        let (artist, title, album) =
            (format!("Artist {}", i % 900), format!("Song {i}"), format!("Album {}", i % 2500));
        json!({"index": i + 1, "label": format!("{artist} - {title}"), "artist": artist, "artists": [artist],
               "title": title, "album": album, "genre": "Rock", "year": 1990, "file": format!("{artist} - {title}.mp3"),
               "duration": 60, "plays": i % 7, "added": 1e9 + i as f64,
               "sort": {"title": title, "artist": artist, "album": album, "disc": 1, "track": 1}})
    };
    (0..count).map(row).collect()
}

fn timed<T>(work: impl FnOnce() -> T) -> (Duration, T) {
    let started = Instant::now();
    let result = work();
    (started.elapsed(), result)
}

fn usual_frame(harness: &mut Harness<Gui>) -> Duration {
    harness.settle();
    let mut frames: Vec<_> = (0..FRAMES).map(|_| timed(|| harness.frame()).0).collect();
    frames.sort();
    frames[FRAMES / 2]
}

/// The window with a library of so many songs, and how long it took to read and show them.
fn open(count: usize) -> (Harness<Gui>, Duration) {
    let (client, mut harness) = start();
    answer(&client, "list --where", songs(count));
    answer(&client, "list --with=plays", songs(count));
    harness.app.browse.source = Source::Library;
    harness.app.shared.stale = true;
    let shown = |harness: &Harness<Gui>| harness.app.browse.shown().len() == count;
    let (took, ()) = timed(|| draw_until(&mut harness, "the songs are shown", shown));
    wait(&mut harness, idle);
    (harness, took)
}

#[test]
fn many_songs_are_as_quick_as_few() {
    let (mut few, _) = open(FEW);
    tell("a frame with 100 songs", usual_frame(&mut few));
    let (mut many, read) = open(MANY);
    tell("20 000 songs read and shown", read);
    let drawn = usual_frame(&mut many);
    tell("a frame with 20 000 songs", drawn);
    assert_eq!(many.all(Role::Row).len(), few.all(Role::Row).len(), "only the rows in sight are drawn");

    let by_title = Order { key: SortKey::Title, reversed: false };
    let (sorted, ()) = timed(|| many.app.browse.set_order(by_title));
    tell("20 000 songs sorted by title", sorted);
    assert_eq!(many.app.browse.shown()[1].title, "Song 1");

    let (chosen, ()) = timed(|| {
        many.shortcut(cpui::Shortcut::command('a'));
        many.settle();
    });
    tell("20 000 songs selected with the keyboard", chosen);
    let selected = usual_frame(&mut many);
    tell("a frame with 20 000 songs selected", selected);
    assert_eq!(many.app.browse.selected().len(), MANY);
    assert!(read < TO_READ && sorted < TO_SORT && chosen < TO_SORT, "{read:?}, {sorted:?}, {chosen:?}");
    assert!(drawn < TO_DRAW && selected < TO_DRAW, "{drawn:?} for a frame, {selected:?} with all selected");
}
