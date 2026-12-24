//! Sorting, and the small things of #141, through the window.

use std::collections::BTreeMap;

use super::features::{answer, until, until_called};
use super::gaps::is_in_place;
use super::*;
use crate::state::sorting::{Order, SortKey};

/// "Mix": Banana, Äpfel, Banana again, Cherry. Cherry was added last.
fn start_sorted() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    let row = |index: usize, title: &str, plain: &str, added: f64| {
        json!({"index": index, "label": title, "artist": "A", "title": title, "file": format!("{title}.mp3"),
               "duration": 60, "pinned": title == "Cherry", "album": "Fruit", "added": added,
               "sort": {"title": plain, "artist": "a", "album": "fruit"}})
    };
    let rows = json!([
        row(1, "Banana", "banana", 1e9),
        row(2, "Äpfel", "apfel", 2e9),
        row(3, "Banana", "banana", 1e9),
        row(4, "Cherry", "cherry", 3e9)
    ]);
    answer(&client, "list --where", rows.clone());
    answer(&client, "list -- Mix", rows);
    harness.app.shared.stale = true;
    wait(&mut harness, |gui| idle(gui) && gui.browse.shown().len() == 4);
    calls(&client);
    (client, harness)
}

fn order(harness: &Harness<Gui>) -> Vec<usize> {
    harness.app.browse.shown().iter().map(|t| t.index).collect()
}

fn header(harness: &mut Harness<Gui>, name: &str) {
    let found = |role| harness.all(role).into_iter().find(|it| it.name().is_some_and(|n| n == name));
    let at = [Role::ColumnHeader, Role::Button].into_iter().find_map(found).expect(name).center();
    harness.click_at(at);
    harness.settle();
}

#[test]
fn a_header_sorts_turns_around_and_gives_the_own_order_back() {
    let (client, mut harness) = start_sorted();
    harness.app.browse.select([3]);
    header(&mut harness, "Title");
    assert_eq!(order(&harness), [2, 1, 3, 4]);
    header(&mut harness, "Title");
    assert_eq!(order(&harness), [4, 1, 3, 2]);
    assert_eq!(harness.app.browse.selected()[0].index, 4, "the selection stays on its song");
    header(&mut harness, "Title");
    assert_eq!(order(&harness), [1, 2, 3, 4]);
    header(&mut harness, "Added");
    assert_eq!(order(&harness), [4, 2, 1, 3], "the newest first");
    assert!(calls(&client).is_empty(), "sorting is only a view");
}

/// The place is found from the row up, whatever the header says of its own size.
#[test]
fn a_header_is_pressed_anywhere_between_the_toolbar_and_the_first_row() {
    let (_, mut harness) = start_sorted();
    let first = harness.all(Role::Row)[0].rect();
    let names = harness.all(Role::ColumnHeader);
    let of = |name: &str| names.iter().find(|it| it.name() == Some(name)).expect(name).rect();
    for (name, key) in [("Title", SortKey::Title), ("Plays", SortKey::Plays), ("Length", SortKey::Length)] {
        let rect = of(name);
        assert!(first.y - (rect.y + rect.h) < 4.0, "no gap below {name}: {rect:?}, {first:?}");
        for y in [first.y - 5.0, first.y - 20.0, first.y - 36.0] {
            for x in [rect.x + 3.0, rect.x + rect.w - 3.0] {
                harness.app.browse.set_order(Order::default());
                harness.settle();
                harness.move_to((x, y));
                harness.settle();
                harness.click_at((x, y));
                harness.settle();
                assert_eq!(harness.app.browse.order().key, key, "{name} at {x}, {y}");
            }
        }
    }
}

/// A failure, too, must not push the list down.
#[test]
fn three_clicks_at_one_point_turn_around_and_give_the_own_order_back() {
    let (client, mut harness) = start_sorted();
    let failed = json!({"ok": false, "data": null, "error": {"message": "No history", "type": "X", "exit_code": 1},
                        "meta": {"warnings": []}});
    client.answers.lock().unwrap().insert(0, ("list --with=plays".into(), failed));
    harness.app.browse.plays.reload();
    wait(&mut harness, |gui| gui.browse.plays.error.is_some());
    for width in [1200, 900] {
        harness.resize(width, 760);
        harness.settle();
        for (name, key) in [("Title", SortKey::Title), ("Plays", SortKey::Plays), ("Length", SortKey::Length)]
        {
            let Some(header) = harness.find(Role::ColumnHeader, name) else { continue };
            let rect = header.rect();
            for x in [rect.x + 1.0, rect.x + rect.w - 1.0] {
                for order in [Order { key, reversed: false }, Order { key, reversed: true }, Order::default()]
                {
                    harness.click_at((x, rect.y + rect.h - 1.0));
                    harness.settle();
                    assert_eq!(harness.app.browse.order(), order, "{name} at {x} in {width}");
                    let now = harness.get(Role::ColumnHeader, name).rect();
                    assert_eq!((now.x, now.y, now.w), (rect.x, rect.y, rect.w), "it stays where it is");
                }
            }
        }
    }
}

#[test]
fn a_header_works_with_the_keyboard_and_says_how_it_sorts() {
    let (_, mut harness) = start_sorted();
    harness.click(Role::ColumnHeader, "Title");
    harness.settle();
    for (key, order, says) in [
        (cpui::Key::Enter, Order { key: SortKey::Title, reversed: true }, Some("Z to A")),
        (cpui::Key::Enter, Order::default(), None),
        (cpui::Key::Enter, Order { key: SortKey::Title, reversed: false }, Some("A to Z")),
    ] {
        harness.key(key);
        harness.settle();
        assert_eq!(harness.app.browse.order(), order);
        assert_eq!(harness.get(Role::ColumnHeader, "Title").node.description(), says);
    }
}

/// The area is a little wider than its text.
#[test]
fn a_header_is_over_its_column() {
    let (_, harness) = start_sorted();
    let label = |text: &str| {
        let found = harness.all(Role::Label).into_iter().find(|it| it.node.value() == Some(text));
        found
            .or_else(|| harness.all(Role::Label).into_iter().find(|it| it.name() == Some(text)))
            .expect(text)
            .rect()
    };
    let header = |name: &str| harness.get(Role::ColumnHeader, name).rect();
    let wider = crate::theme::space::TIGHT;
    assert!((label("Fruit").x - header("Album").x - wider).abs() < 1.5);
    let length = (label("1:00"), header("Length"));
    assert!((length.0.x + length.0.w - length.1.x - length.1.w + wider).abs() < 1.5, "{length:?}");
}

/// The third row is the second Banana, which is the third in the playlist too; the first row is not. The
/// message about the first one is over the end of the menu, so it is closed.
#[test]
fn removing_from_a_sorted_playlist_takes_the_right_song() {
    let (client, mut harness) = start_sorted();
    header(&mut harness, "Title");
    choose(&mut harness, 2, "Remove…");
    harness.click(Role::Button, "Remove");
    until_called(&client, &mut harness, "playlist drop");
    harness.click(Role::Button, "Close");
    choose(&mut harness, 0, "Remove…");
    harness.click(Role::Button, "Remove");
    let calls = until_called(&client, &mut harness, "playlist drop -- Mix 2");
    assert!(calls.contains(&"playlist drop -- Mix 2".to_owned()), "{calls:?}");
}

#[test]
fn a_sorted_list_plays_as_it_is_shown() {
    let (client, mut harness) = start_sorted();
    header(&mut harness, "Added");
    choose(&mut harness, 3, "Play");
    let calls = until_called(&client, &mut harness, "query");
    let line =
        "query -- list --repeats -- \"Mix\" | sort added | play --background --start 4 --song \"Banana.mp3\"";
    assert_eq!(calls, [line]);
}

#[test]
fn songs_move_only_in_the_own_order() {
    let (_, mut harness) = start_sorted();
    assert!(harness.find(Role::Button, "Drag Cherry").is_some());
    header(&mut harness, "Title");
    assert!(harness.find(Role::Button, "Drag Cherry").is_none());
    let (x, y) = harness.all(Role::Row)[1].center();
    harness.click_at((x, y));
    harness.settle();
    assert!(!shows(&harness, "Switch to own order"), "a click is no drag");
    harness.press_at((x, y));
    harness.move_to((x, y + 60.0));
    harness.release_at((x, y + 60.0));
    harness.frame();
    assert!(shows(&harness, "Sorted by title. Switch to own order to move songs."));
    is_in_place(&mut harness, "Sorted by title");
    harness.release_at((x, y + 30.0));
    harness.click(Role::Button, "Own order");
    harness.settle();
    assert_eq!(order(&harness), [1, 2, 3, 4]);
    assert!(harness.find(Role::Button, "Drag Cherry").is_some());
}

/// The menu stays open, for the direction.
#[test]
fn an_order_is_chosen_in_the_menu_and_saved_for_good() {
    let (client, mut harness) = start_sorted();
    harness.click(Role::Button, "Sort: Own order");
    harness.click(Role::MenuItemCheckBox, "Date added");
    harness.settle();
    assert_eq!(order(&harness), [4, 2, 1, 3]);
    assert!(harness.find(Role::Button, "Sort: Date added, Newest first").is_some());
    harness.click(Role::MenuItemCheckBox, "Oldest first");
    harness.settle();
    assert_eq!(order(&harness), [1, 3, 2, 4]);
    harness.key(cpui::Key::Escape);
    harness.settle();
    harness.click(Role::Button, "More");
    harness.click(Role::MenuItem, "Save this order");
    let calls = until_called(&client, &mut harness, "playlist sort");
    assert_eq!(calls, ["playlist sort --reverse -- Mix added"]);
    wait(&mut harness, idle);
    assert_eq!(harness.app.browse.order(), Order::default());
}

#[test]
fn every_list_keeps_its_order() {
    let (_, mut harness) = start_sorted();
    assert_eq!(harness.app.browse.order().key, SortKey::Own);
    header(&mut harness, "Title");
    harness.click(Role::Link, "Library");
    wait(&mut harness, idle);
    assert_eq!(harness.app.browse.order().key, SortKey::Artist);
    harness.click(Role::Link, "Mix");
    wait(&mut harness, idle);
    assert_eq!(order(&harness), [2, 1, 3, 4]);
    let title = Order { key: SortKey::Title, reversed: false };
    assert_eq!(harness.app.window.state.orders, BTreeMap::from([("playlist:Mix".to_owned(), title)]));
}

#[test]
fn plays_are_read_apart_and_sort_when_they_are_there() {
    let (client, mut harness) = start_sorted();
    let rows =
        json!([{"file": "Äpfel.mp3", "plays": 7, "last_played": 5.0}, {"file": "Cherry.mp3", "plays": 9}]);
    answer(&client, "list --with=plays", rows);
    harness.app.browse.set_order(Order { key: SortKey::Plays, reversed: false });
    harness.app.browse.plays.reload();
    wait(&mut harness, |gui| gui.browse.shown()[0].plays == Some(9));
    assert_eq!(order(&harness), [4, 2, 1, 3]);
    assert!(shows(&harness, "7"));
}

#[test]
fn a_narrow_window_has_fewer_columns() {
    let (_, mut harness) = start_sorted();
    let names = |harness: &mut Harness<Gui>, width| {
        harness.resize(width, 760);
        harness.settle();
        let there = |name: &&str| {
            [Role::ColumnHeader, Role::Button]
                .iter()
                .any(|&role| harness.all(role).iter().any(|it| it.name().is_some_and(|n| n == *name)))
        };
        ["Title", "Album", "Added", "Plays", "Length"].into_iter().filter(there).collect::<Vec<_>>()
    };
    assert_eq!(names(&mut harness, 1200), ["Title", "Album", "Added", "Plays", "Length"]);
    assert_eq!(names(&mut harness, 1000), ["Title", "Album", "Plays", "Length"]);
    assert_eq!(names(&mut harness, 900), ["Title", "Album", "Plays", "Length"], "a narrow window has a rail");
    harness.app.window.state.sidebar.width = size::SIDEBAR_MAX;
    assert_eq!(names(&mut harness, 1000), ["Title", "Length"], "beside a wide sidebar");
}

/// Without optimisation it is many times slower.
#[test]
fn ten_thousand_songs_are_sorted_at_once() {
    let mut tracks: Vec<crate::state::library::Track> = (0..10_000_usize)
        .map(|i| {
            let mut track = crate::state::library::Track { index: i, ..Default::default() };
            track.sort.title = format!("song {}", i * 7919 % 10_007);
            track
        })
        .collect();
    let start = std::time::Instant::now();
    crate::state::sorting::sort(&mut tracks, Order { key: SortKey::Title, reversed: false });
    let most = Duration::from_millis(if cfg!(debug_assertions) { 500 } else { 50 });
    assert!(start.elapsed() < most, "{:?}", start.elapsed());
}

#[test]
fn the_details_open_only_when_asked() {
    let (_, mut harness) = start_sorted();
    let row = harness.all(Role::Row)[1].center();
    harness.click_at(row);
    harness.settle();
    assert!(!harness.app.tracks.pane && harness.app.browse.inspected.is_empty());
    harness.shortcut(cpui::Shortcut::new('i'));
    harness.settle();
    assert!(harness.app.tracks.pane);
    assert_eq!(harness.app.browse.inspected, "Äpfel.mp3");
    assert!(harness.find(Role::Button, "Hide details").is_some());
    harness.click(Role::TextInput, "Search");
    harness.type_text("i");
    harness.shortcut(cpui::Shortcut::new('i'));
    harness.settle();
    assert!(harness.app.tracks.pane, "a letter in a field is only text");
}

#[test]
fn a_pin_says_what_it_means() {
    let (_, harness) = start_sorted();
    let pins =
        [Role::Image, Role::Label, Role::GenericContainer].into_iter().flat_map(|role| harness.all(role));
    let pins = pins.filter(|it| it.name().is_some_and(|name| name == "Pinned: a sync does not remove it"));
    assert_eq!(pins.count(), 1);
}

#[test]
fn only_a_cut_name_has_a_tooltip() {
    let (client, mut harness) = start();
    let long = "A playlist with a name that is much too long for the sidebar";
    answer(&client, "list", json!([{"name": "Mix", "tracks": 3}, {"name": long, "tracks": 1}]));
    answer(&client, "list --where", json!([]));
    answer(&client, "list -- ", json!([]));
    harness.app.shared.stale = true;
    until(&mut harness, "Mix");
    wait(&mut harness, |gui| {
        gui.shared.known_playlists().len() == 2 && gui.shared.known_playlists()[1].name == long
    });
    let tip = |harness: &mut Harness<Gui>, name: &str| {
        let at = harness.get(Role::Link, name).center();
        harness.move_to(at);
        harness.advance(Duration::from_secs(2));
        harness.settle();
        harness.all(Role::Tooltip).len()
    };
    assert_eq!(tip(&mut harness, "Mix"), 0);
    assert_eq!(tip(&mut harness, long), 1);
}

#[test]
fn recommendations_can_be_found_at_once() {
    let (_, mut harness) = start();
    harness.click(Role::Link, "Discover");
    assert!(!harness.get(Role::Button, "Find more").node.is_disabled());
    harness.click(Role::ComboBox, "Based on");
    harness.click(Role::ListBoxOption, "An artist");
    harness.settle();
    assert!(harness.get(Role::Button, "Find more").node.is_disabled());
    assert!(shows(&harness, "Type the name of an artist first."));
}

#[test]
fn an_example_runs_with_a_click_unless_it_changes_something() {
    let (client, mut harness) = start();
    open_tool(&mut harness, "Query");
    harness.click(Role::Button, "Write it: Puts them into a playlist");
    harness.settle();
    assert!(calls(&client).is_empty());
    harness.click(Role::Button, "Run: The 20 songs you play most");
    let calls = until_called(&client, &mut harness, "query");
    assert_eq!(calls, ["query -- from library sort by plays limit 20"]);
}
