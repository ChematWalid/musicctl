//! A song that is dragged by its handle can be let go anywhere in its list.

use super::dragging::{Point, carry};
use super::features::{answer, until_called};
use super::player::{queue, report};
use super::*;
use crate::state::sorting::{Order, SortKey};
use crate::theme::space;

/// Nearer to an edge of a row than its cover and its text are.
const NEAR: f32 = 4.0;
const MANY: usize = 40;
const QUEUED: [&str; 7] = ["One", "Two", "Three", "Four", "Five", "Six", "Seven"];
const LEFT: f32 = 20.0;

fn songs(count: usize) -> Value {
    let row = |i: usize| {
        json!({"index": i + 1, "label": format!("A - Song {i}"), "artist": "A", "title": format!("Song {i}"),
               "album": "Harbour", "file": format!("{i}.mp3"), "duration": 60, "plays": 2})
    };
    (0..count).map(row).collect()
}

/// "Mix" with so many songs, where all columns have room.
fn playlist(count: usize) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    harness.resize(1366, 768);
    answer(&client, "list ", songs(count));
    harness.app.shared.stale = true;
    wait(&mut harness, |gui| idle(gui) && gui.browse.shown().len() == count);
    (client, harness)
}

/// What plays next, with a song that was added and others after it: two headings are between them.
fn up_next() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    harness.resize(1366, 768);
    report(&client, &mut harness, json!({}));
    answer(&client, "player queue", queue(&QUEUED, 1));
    harness.app.queue.tracks.reload();
    harness.click(Role::Button, "Up next");
    wait(&mut harness, |gui| gui.queue.is_settled());
    (client, harness)
}

fn grip(harness: &Harness<Gui>, title: &str) -> Point {
    harness.get(Role::Button, &format!("Drag {title}")).center()
}

/// The row of `title`.
fn row(harness: &Harness<Gui>, title: &str) -> cpui::Rect {
    let (x, y) = grip(harness, title);
    let rows = harness.all(Role::Row).into_iter().map(|row| row.rect());
    rows.into_iter().find(|row| row.contains(x, y)).expect("the row of the grip")
}

fn column(harness: &Harness<Gui>, name: &str) -> f32 {
    harness.get(Role::ColumnHeader, name).center().0
}

/// Drags `title` by its handle to `to`, and returns the change that was asked for.
fn drop_at(client: &Fake, harness: &mut Harness<Gui>, title: &str, to: Point) -> String {
    calls(client);
    let from = grip(harness, title);
    carry(harness, from, to);
    harness.release_at(to);
    for _ in 0..10 {
        harness.frame();
        std::thread::sleep(Duration::from_millis(5));
    }
    wait(harness, |gui| idle(gui) && (gui.queue.tracks.is_new() || gui.queue.is_settled()));
    calls(client).into_iter().filter(|line| line.contains(" move ")).collect::<Vec<_>>().join("; ")
}

/// Drops `title` at each of these places and tells all that went wrong at once.
fn check(client: &Fake, harness: &mut Harness<Gui>, title: &str, places: &[(&str, Point, &str)]) {
    let wrong: Vec<_> = places
        .iter()
        .map(|(place, to, wanted)| (place, drop_at(client, harness, title, *to), wanted))
        .filter(|(_, asked, wanted)| asked != *wanted)
        .collect();
    assert!(wrong.is_empty(), "(place, asked for, wanted): {wrong:#?}");
}

#[test]
fn every_column_of_a_playlist_takes_a_song() {
    let (client, mut harness) = playlist(MANY);
    let over = row(&harness, "Song 4");
    let (upper, lower) = (over.y + over.h * 0.3, over.y + over.h * 0.7);
    let number = grip(&harness, "Song 4").0 + 30.0;
    let [title, album, plays, length] =
        ["Title", "Album", "Plays", "Length"].map(|name| column(&harness, name));
    let (before, after) = ("playlist move --to=4 -- Mix 2", "playlist move --to=5 -- Mix 2");
    let places = [
        ("title", (title, upper), before),
        ("number", (number, upper), before),
        ("number, lower half", (number, lower), after),
        ("album", (album, upper), before),
        ("album, lower half", (album, lower), after),
        ("plays", (plays, upper), before),
        ("length", (length, upper), before),
        ("length, lower half", (length, lower), after),
    ];
    check(&client, &mut harness, "Song 1", &places);
}

#[test]
fn the_edges_of_a_row_take_a_song_and_nothing_is_between_two_rows() {
    let (client, mut harness) = playlist(MANY);
    let (before, after) = ("playlist move --to=3 -- Mix 1", "playlist move --to=4 -- Mix 1");
    for text in [1.0, 1.5] {
        harness.ctx.set_system_text_scale(text);
        harness.settle();
        let over = row(&harness, "Song 3");
        let title = column(&harness, "Title");
        let places = [
            ("under the upper edge", (title, over.y + NEAR), before),
            ("over the lower edge", (title, over.bottom() - NEAR), after),
            ("on the line between two rows", (title, over.bottom()), after),
            ("over the upper edge, on the row before", (title, over.y - NEAR), before),
        ];
        check(&client, &mut harness, "Song 0", &places);
    }
}

#[test]
fn below_the_last_song_is_the_end() {
    let (client, mut harness) = playlist(5);
    let last = row(&harness, "Song 4");
    let title = column(&harness, "Title");
    let end = "playlist move --to=5 -- Mix 2";
    let places = [
        ("last row, lower edge", (title, last.bottom() - NEAR), end),
        ("just below it", (title, last.bottom() + NEAR), end),
        ("far below it", (title, last.bottom() + last.h), end),
    ];
    check(&client, &mut harness, "Song 1", &places);
}

#[test]
fn a_list_that_is_scrolled_takes_a_song_where_it_is_let_go() {
    let (client, mut harness) = playlist(MANY);
    let list = grip(&harness, "Song 4");
    harness.scroll_at(list, 0.0, 630.0);
    harness.settle();
    let over = row(&harness, "Song 15");
    assert!(over.y < 600.0, "it is scrolled: {over:?}");
    let (title, album) = (column(&harness, "Title"), column(&harness, "Album"));
    let places = [
        ("title", (title, over.y + over.h * 0.3), "playlist move --to=15 -- Mix 14"),
        ("album", (album, over.y + over.h * 0.3), "playlist move --to=15 -- Mix 14"),
        ("lower edge", (title, over.bottom() - NEAR), "playlist move --to=16 -- Mix 14"),
    ];
    check(&client, &mut harness, "Song 13", &places);
}

/// The rows 0, 2 and 4 are headings: there a song goes to the nearest gap. Nothing goes before the song that plays.
#[test]
fn the_queue_takes_a_song_on_its_whole_rows() {
    let (client, mut harness) = up_next();
    let over = row(&harness, "Five");
    let rows: Vec<_> = harness.all(Role::Row).into_iter().map(|row| row.rect()).collect();
    let (left, title, right) = (over.x + LEFT, over.x + 0.4 * over.w, over.right() - LEFT);
    let length = right - 60.0;
    let middle = |row: usize| rows[row].y + 0.5 * rows[row].h;
    let (before, after) = ("player queue move 7-7 5", "player queue move 7-7 6");
    let plays = "player queue move 7-7 3";
    let places = [
        ("title", (title, over.y + over.h * 0.3), before),
        ("handle", (left, over.y + over.h * 0.3), before),
        ("length", (length, over.y + over.h * 0.3), before),
        ("length, lower half", (length, over.y + over.h * 0.7), after),
        ("cross", (right, over.y + over.h * 0.3), before),
        ("upper edge", (title, over.y + NEAR), before),
        ("lower edge", (title, over.bottom() - NEAR), after),
        ("between two rows", (title, over.bottom()), after),
        ("plays, upper half", (title, rows[1].y + over.h * 0.3), plays),
        ("plays, lower edge", (title, rows[1].bottom() - NEAR), plays),
        ("plays, length", (length, rows[1].y + over.h * 0.3), plays),
        ("first heading", (title, middle(0)), plays),
        ("second heading", (title, middle(2)), plays),
        ("third heading, upper half", (title, rows[4].y + NEAR), "player queue move 7-7 4"),
        ("third heading, lower half", (title, rows[4].bottom() - NEAR), "player queue move 7-7 4"),
    ];
    check(&client, &mut harness, "Seven", &places);
    let below = (title, rows.last().unwrap().bottom() + NEAR);
    check(&client, &mut harness, "Three", &[("below the last", below, "player queue move 7-3 7")]);
}

/// How much of the upper edge of `row`, without the margin that a page may cut, has another colour than in `before`.
fn lit(before: &[u32], harness: &Harness<Gui>, row: cpui::Rect) -> f32 {
    let now = harness.snapshot();
    let at = |x: usize| row.y as usize * now.width as usize + x;
    let (from, to) = ((row.x + space::MEDIUM) as usize, (row.right() - space::MEDIUM) as usize);
    (from..to).filter(|&x| now.pixels[at(x)] != before[at(x)]).count() as f32 / (to - from) as f32
}

/// The size of the window and of its text, and whether it is dark.
type Look = ((u32, u32), f32, bool);
const LARGE: [Look; 2] = [((1366, 768), 1.0, false), ((1366, 768), 1.0, true)];
const SMALL: [Look; 1] = [((900, 480), 1.5, false)];

/// Drags `title` over the upper edge of the row of `over`, where the pointer is at `part` of its width.
fn line_is_whole(
    harness: &mut Harness<Gui>,
    looks: &[Look],
    name: &str,
    (title, over, part): (&str, &str, f32),
) {
    for &(size, text, dark) in looks {
        harness.resize(size.0, size.1);
        harness.ctx.set_system_text_scale(text);
        harness.ctx.set_theme(if dark {
            theme::dark(Tint::default())
        } else {
            theme::light(Tint::default())
        });
        harness.settle();
        let (from, over) = (grip(harness, title), row(harness, over));
        harness.move_to((over.x + part * over.w, over.y + NEAR));
        harness.settle();
        let before = harness.snapshot().pixels.clone();
        carry(harness, from, (over.x + part * over.w, over.y + NEAR));
        let side = if dark { "dark" } else { "light" };
        picture(harness, &format!("{name}-{}-{side}", size.0));
        let share = lit(&before, harness, over);
        harness.key(cpui::Key::Escape);
        harness.release();
        harness.settle();
        assert!(share > 0.99, "{name}, {size:?}, {side}: the line is over {share} of the row");
    }
}

#[test]
fn the_line_shows_the_place_over_the_whole_width() {
    let (_client, mut harness) = playlist(MANY);
    for looks in [&LARGE[..], &SMALL] {
        line_is_whole(&mut harness, looks, "playlist-number", ("Song 0", "Song 2", 0.08));
        line_is_whole(&mut harness, looks, "playlist-album", ("Song 0", "Song 2", 0.6));
    }
    let (_client, mut harness) = up_next();
    line_is_whole(&mut harness, &LARGE, "queue", ("Three", "Four", 0.8));
    line_is_whole(&mut harness, &SMALL, "queue", ("Three", "Three", 0.8));
}

#[test]
fn a_list_in_another_order_and_the_library_take_no_song() {
    let (client, mut harness) = playlist(MANY);
    harness.app.browse.set_order(Order { key: SortKey::Title, ..Order::default() });
    wait(&mut harness, idle);
    let no_song_moves = |harness: &mut Harness<Gui>, says: bool| {
        assert!(harness.find(Role::Button, "Drag Song 1").is_none());
        let rows = harness.all(Role::Row);
        let (from, over) = (rows[1].center(), rows[4].rect());
        calls(&client);
        carry(harness, from, (from.0, over.y + NEAR));
        assert!(!shows(harness, "Move here"));
        assert!(!says || shows(harness, "Switch to own order to move songs"));
        harness.release_at((from.0, over.y + NEAR));
        std::thread::sleep(Duration::from_millis(60));
        wait(harness, idle);
        assert!(calls(&client).is_empty());
    };
    no_song_moves(&mut harness, true);
    harness.app.browse.source = Source::Library;
    harness.app.shared.stale = true;
    wait(&mut harness, |gui| idle(gui) && gui.browse.shown().len() == MANY);
    no_song_moves(&mut harness, false);
}

/// A rule or a new day fills it again, in an order of its own.
#[test]
fn a_playlist_that_tarab_fills_keeps_its_order() {
    for kind in ["smart", "daily"] {
        let (client, mut harness) = start();
        answer(&client, "list", json!([{"name": "Mix", "tracks": 5, "kind": kind}]));
        answer(&client, "list ", songs(5));
        harness.app.shared.stale = true;
        wait(&mut harness, |gui| idle(gui) && gui.browse.shown().len() == 5);
        assert!(harness.find(Role::Button, "Drag Song 1").is_none(), "{kind}: it has a handle");
        harness.secondary_click_at(harness.all(Role::Row)[1].center());
        harness.settle();
        assert!(harness.find(Role::MenuItem, "Remove").is_some());
        assert!(harness.find(Role::MenuItem, "Move").is_none(), "{kind}: the menu moves it");
        harness.key(cpui::Key::Escape);
        harness.settle();
        calls(&client);
        harness.app.browse.select([1]);
        harness.shortcut(cpui::Shortcut::parse("alt-d").unwrap());
        harness.settle();
        assert!(calls(&client).iter().all(|line| !line.contains(" move ")), "{kind}: a key moves it");
    }
}

/// Not only by its handle, and with all that are selected.
#[test]
fn the_selected_songs_move_together_by_any_part_of_a_row() {
    for by_handle in [false, true] {
        let (client, mut harness) = playlist(MANY);
        harness.app.browse.select([1, 3]);
        harness.settle();
        let (title, handle) = (column(&harness, "Title"), grip(&harness, "Song 3"));
        let from = if by_handle { handle } else { (title, handle.1) };
        let to = (title, row(&harness, "Song 6").y + NEAR);
        calls(&client);
        carry(&mut harness, from, to);
        assert!(shows(&harness, "2 songs") && shows(&harness, "Move here"), "by its handle: {by_handle}");
        picture(&harness, "drag-in-list");
        harness.release_at(to);
        let lines = until_called(&client, &mut harness, "playlist move");
        assert_eq!(lines, ["playlist move --to=5 -- Mix 2 4"]);
    }
}

#[test]
fn a_list_scrolls_while_a_song_is_held_at_its_edge() {
    let (client, mut harness) = playlist(MANY);
    let (from, title) = (grip(&harness, "Song 1"), column(&harness, "Title"));
    let list = harness.all(Role::Table)[0].rect();
    let edge = (title, list.bottom() - NEAR);
    carry(&mut harness, from, edge);
    for _ in 0..20 {
        harness.advance(Duration::from_millis(200));
    }
    harness.release_at(edge);
    let lines = until_called(&client, &mut harness, "playlist move");
    assert_eq!(lines, ["playlist move --to=40 -- Mix 2"], "it went to the end");
}

#[test]
fn a_finger_drags_a_song_by_its_handle_after_it_rested_there() {
    let (client, mut harness) = playlist(MANY);
    let (from, over) = (grip(&harness, "Song 1"), row(&harness, "Song 5"));
    let to = (from.0, over.y + NEAR);
    harness.move_to(from);
    let input = &mut harness.ctx.input;
    (input.touch, input.secondary, input.down) = (true, true, true);
    harness.frame();
    harness.ctx.input.touch = true;
    harness.move_to(to);
    assert!(shows(&harness, "Move here") && harness.find(Role::MenuItem, "Play").is_none());
    harness.release_at(to);
    let lines = until_called(&client, &mut harness, "playlist move");
    assert_eq!(lines, ["playlist move --to=5 -- Mix 2"]);
}
