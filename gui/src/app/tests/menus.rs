//! What a right click, the key for menus and the "…" open, and what is chosen there.

use cpui::{Key, Shortcut};

use super::features::{answer, until, until_called};
use super::*;
use crate::theme::space;

/// The items that are shown, also those that are greyed.
fn items(harness: &Harness<Gui>) -> Vec<String> {
    let items = harness.all(Role::MenuItem);
    items.iter().filter_map(|item| item.name().map(str::to_owned)).collect()
}

fn menu_key(harness: &mut Harness<Gui>) {
    harness.shortcut(Shortcut::parse("shift-f10").unwrap());
    harness.settle();
}

fn focused(harness: &Harness<Gui>) -> String {
    harness.focused().and_then(|it| it.name().map(str::to_owned)).unwrap_or_default()
}

/// The window has room for the whole menu below the row.
#[test]
fn the_key_opens_the_menu_of_the_selected_song() {
    let (client, mut harness) = start();
    harness.resize(1200, 900);
    harness.settle();
    let row = harness.all(Role::Row)[1].center();
    harness.click_at(row);
    harness.secondary_click_at(row);
    let by_mouse = items(&harness);
    harness.key(Key::Escape);
    harness.settle();
    assert!(items(&harness).is_empty());

    menu_key(&mut harness);
    assert_eq!(items(&harness), by_mouse, "the same menu");
    assert_eq!(focused(&harness), "Play");
    let first = harness.get(Role::MenuItem, "Play").rect();
    assert!(first.y > row.1 && first.y < row.1 + 60.0, "below its row: {first:?}, {row:?}");
    harness.key(Key::Down);
    assert_eq!(focused(&harness), "Play only this");
    harness.key(Key::Escape);
    harness.settle();
    assert!(items(&harness).is_empty());
    menu_key(&mut harness);
    assert_eq!(focused(&harness), "Play", "the table had the keyboard again");
    harness.key(Key::Down);
    harness.key(Key::Down);
    harness.key(Key::Enter);
    let lines = until_called(&client, &mut harness, "query");
    assert!(lines[0].ends_with("| play --background --next"), "{lines:?}");
    assert!(harness.app.browse.selection.iter().eq([&1]), "the keys of the menu moved no row");
}

#[test]
fn a_submenu_opens_in_its_place_and_escape_goes_back_one_step() {
    let (_, mut harness) = start();
    harness.click_at(harness.all(Role::Row)[1].center());
    menu_key(&mut harness);
    while focused(&harness) != "Add to" {
        harness.key(Key::Down);
    }
    harness.key(Key::Right);
    harness.settle();
    assert_eq!(focused(&harness), "New playlist…");
    harness.key(Key::Escape);
    harness.settle();
    assert!(!items(&harness).contains(&"New playlist…".to_owned()));
    assert_eq!(focused(&harness), "Add to");
    harness.key(Key::Enter);
    harness.settle();
    while focused(&harness) != "Other" {
        harness.key(Key::Down);
    }
    harness.key(Key::Enter);
    until(&mut harness, "Added songs to Other");
}

/// A press elsewhere closes this menu, and that of the other row comes.
#[test]
fn a_right_click_on_a_name_or_button_in_a_row_is_one_on_the_row() {
    let (_, mut harness) = start();
    harness.resize(1200, 1200);
    harness.settle();
    let artists: Vec<_> = harness.all(Role::Link).into_iter().filter(|it| it.name() == Some("A")).collect();
    harness.secondary_click_at(artists[1].center());
    harness.settle();
    let selected = |harness: &Harness<Gui>| harness.app.browse.selection.iter().copied().collect::<Vec<_>>();
    assert_eq!((selected(&harness), artists.len()), (vec![1], 3));
    let shown = items(&harness);
    assert!(shown.contains(&"Show in folder".to_owned()), "{shown:?}");
    harness.secondary_click_at(artists[0].center());
    harness.settle();
    assert_eq!(selected(&harness), [0]);
    let shown = items(&harness);
    assert_eq!(shown.iter().filter(|item| *item == "Play").count(), 1, "{shown:?}");
    harness.click_at((700.0, 20.0));
    harness.settle();
    assert!(items(&harness).is_empty());
}

#[test]
fn the_pointer_opens_what_is_beside_an_item_and_may_cross_others() {
    let (_, mut harness) = start();
    choose(&mut harness, 0, "Add to");
    harness.settle();
    let target = harness.get(Role::MenuItem, "New playlist…").center();
    harness.move_to(harness.get(Role::MenuItem, "Like").center());
    harness.frame();
    assert!(harness.find(Role::MenuItem, "New playlist…").is_some(), "on its way");
    harness.move_to(target);
    harness.advance(Duration::from_secs(1));
    assert!(harness.find(Role::MenuItem, "New playlist…").is_some());
    harness.move_to(harness.get(Role::MenuItem, "Like").center());
    for _ in 0..4 {
        harness.advance(Duration::from_millis(200));
    }
    assert!(harness.find(Role::MenuItem, "New playlist…").is_none(), "it stayed there");
}

#[test]
fn a_right_click_selects_the_row_unless_it_is_selected() {
    let (_, mut harness) = start();
    let rows: Vec<_> = harness.all(Role::Row).iter().map(|row| row.center()).collect();
    harness.click_at(rows[0]);
    harness.secondary_click_at(rows[1]);
    assert!(harness.app.browse.selection.iter().eq([&1]));
    harness.key(Key::Escape);
    harness.settle();
    harness.app.browse.selection = [0, 1].into();
    harness.frame();
    harness.secondary_click_at(rows[1]);
    assert!(items(&harness).contains(&"Play 2 songs".to_owned()));
    assert_eq!(harness.app.browse.selection.len(), 2);
}

/// The row of "Mix" has the keyboard.
#[test]
fn a_playlist_of_the_sidebar_plays_later_and_has_a_menu_for_the_keyboard() {
    let (client, mut harness) = start();
    harness.secondary_click(Role::Link, "Mix");
    harness.click(Role::MenuItem, "Play next");
    let lines = until_called(&client, &mut harness, "query");
    assert_eq!(lines[0], r#"query -- list -- "Mix" | play --background --next"#);
    harness.secondary_click(Role::Link, "Mix");
    harness.click(Role::MenuItem, "Shuffle");
    let lines = until_called(&client, &mut harness, "play");
    assert_eq!(lines[0], "play --background --shuffle=on -- Mix");
    while focused(&harness) != "Mix" {
        harness.key(Key::Tab);
    }
    menu_key(&mut harness);
    assert_eq!(focused(&harness), "Play");
    harness.key(Key::Escape);
    harness.settle();
    assert_eq!(focused(&harness), "Mix");
}

/// The menu is not of the playlist that is open.
#[test]
fn earlier_versions_and_a_private_push_are_in_each_menu_of_a_playlist() {
    let (client, mut harness) = start();
    let old = json!({"id": "7", "until": "2026-12-01T14:03:05+01:00", "tracks": 7, "change": ""});
    answer(&client, "undo --list -- Other", json!({"playlist": "Other", "versions": [old]}));
    harness.secondary_click(Role::Link, "Other");
    harness.click(Role::MenuItem, "Earlier versions…");
    until(&mut harness, "Earlier versions of Other");
    until(&mut harness, "Until Tuesday 1 December, 14:03");
    calls(&client);
    harness.click(Role::Button, "Go back to the version until Tuesday 1 December, 14:03");
    assert_eq!(until_called(&client, &mut harness, "undo"), ["undo --to=7 -- Other"]);

    harness.app.page = Page::Playlists;
    harness.settle();
    harness.click(Role::Button, "Other");
    harness.settle();
    menu_key(&mut harness);
    assert!(items(&harness).contains(&"Earlier versions…".to_owned()), "a card");
    harness.click(Role::MenuItem, "Push or export");
    harness.settle();
    harness.click(Role::MenuItem, "Push to YouTube Music…");
    harness.settle();
    harness.click(Role::Button, "Push");
    let lines = until_called(&client, &mut harness, "push");
    assert!(lines.contains(&"push ytmusic --privacy=PRIVATE -- Other".to_owned()), "{lines:?}");
}

#[test]
fn beside_the_playlists_there_is_the_menu_for_new_ones() {
    let (_, mut harness) = start();
    let last = harness.get(Role::Link, "Other").rect();
    harness.secondary_click_at((last.x + 40.0, last.bottom() + 60.0));
    let items = items(&harness);
    assert!(items.contains(&"New smart playlist…".to_owned()), "{items:?}");
}

#[test]
fn songs_that_are_there_already_are_said() {
    let (client, mut harness) = start();
    let added = |added, skipped| json!({"tracks": [], "actions": [{"action": "add", "added": added, "skipped": skipped}]});
    answer(&client, "query -- list", added(2, 1));
    let add = |harness: &mut Harness<Gui>| {
        choose(harness, 0, "Add to");
        harness.click(Role::MenuItem, "Other");
        wait(harness, idle);
    };
    add(&mut harness);
    assert!(shows(&harness, "Added 2 songs to Other") && shows(&harness, "2 added, 1 was there already"));
    harness.app.shared.undo = None;
    answer(&client, "query -- list", added(0, 1));
    add(&mut harness);
    assert!(shows(&harness, "It is in Other already"));
    assert!(harness.app.shared.undo.is_none(), "there is nothing to take back");
}

#[test]
fn a_song_is_shown_in_its_folder_and_copied() {
    let (client, mut harness) = start();
    choose(&mut harness, 1, "Show in folder");
    assert_eq!(until_called(&client, &mut harness, "reveal"), ["reveal -- Two.mp3"]);
    choose(&mut harness, 1, "Copy artist and title");
    harness.settle();
    assert!(shows(&harness, "Copied artist and title"));
}

#[test]
fn similar_songs_are_looked_for_on_discover() {
    let (client, mut harness) = start();
    choose(&mut harness, 1, "Find similar songs");
    let lines = until_called(&client, &mut harness, "recommend");
    assert!(lines[0].contains("--seed=A - Two"), "{lines:?}");
    assert!(harness.app.page == Page::Discover);
}

#[test]
fn with_many_playlists_there_is_a_field_to_find_one() {
    let (client, mut harness) = start();
    let many: Vec<_> = (0..12).map(|i| json!({"name": format!("List {i}"), "tracks": 1})).collect();
    answer(&client, "list --playlists", json!(many));
    let mut known = harness.app.shared.playlists.value.take().unwrap();
    known.extend(
        (0..12).map(|i| crate::state::library::Playlist { name: format!("List {i}"), ..Default::default() }),
    );
    harness.app.shared.playlists.value = Some(known);
    choose(&mut harness, 0, "Add to");
    harness.settle();
    harness.click(Role::TextInput, "Find");
    harness.type_text("list 7");
    harness.settle();
    let items = items(&harness);
    assert!(items.contains(&"List 7".to_owned()) && !items.contains(&"List 8".to_owned()), "{items:?}");
    assert!(items.contains(&"New playlist…".to_owned()));
}

/// Whatever is shown as a row, a card or a line can be asked what can be done with it.
///
/// What is in the sidebar does not count.
#[test]
fn every_row_has_a_menu() {
    let (client, mut harness) = start();
    let song = |title: &str| {
        json!({"file": format!("{title}.mp3"), "label": format!("A - {title}"), "artist": "A",
                                    "title": title, "album": "X", "tracks": 1, "plays": 3, "name": title,
                                    "url": "https://example.org/a", "duration": 60.0, "seed": "", "albums": 1})
    };
    answer(&client, "artists", json!([song("Ann")]));
    answer(&client, "albums", json!([song("Red")]));
    answer(
        &client,
        "history",
        json!({"plays": [{"played_at": "2026-01-01T10:00:00", "artist": "A", "title": "One",
                                                 "file": "One.mp3"}]}),
    );
    answer(&client, "recommend last", json!({"recommendations": [song("New")]}));
    client.say(json!({"type": "activity", "entry": {"id": "1", "at": "2026-01-02T03:04:05+00:00",
        "origin": "gui", "command": "sync", "title": "Nightly sync", "seconds": 1.0, "state": "done"}}));
    answer(&client, "smart list", json!([{"name": "Best", "tracks": 3}]));
    let mut check = |page: Page, tab: Option<&str>, wanted: &str, name: &str| {
        harness.app.page = page;
        harness.frame();
        if let Some(tab) = tab {
            harness.click(Role::Tab, tab);
        }
        until(&mut harness, name);
        harness.settle();
        let roles = [Role::Label, Role::Button, Role::Link, Role::Heading];
        let all = roles.into_iter().flat_map(|role| harness.all(role));
        let found = all
            .into_iter()
            .find(|it| [it.name(), it.node.value()].contains(&Some(name)) && it.rect().x > 240.0);
        let at = found.unwrap_or_else(|| panic!("{name} on {page:?}")).center();
        harness.secondary_click_at(at);
        harness.settle();
        let items = items(&harness);
        assert!(items.iter().any(|item| item == wanted), "{page:?}: {name} has {items:?}");
        harness.key(Key::Escape);
        harness.settle();
    };
    check(Page::Tracks, None, "Find similar songs", "Two");
    check(Page::Playlists, None, "Push or export", "Other");
    check(Page::Artists, None, "Shuffle", "Ann");
    check(Page::Albums, None, "Go to artist", "Red");
    check(Page::Stats, Some("Recently played"), "Show in folder", "One");
    check(Page::Discover, None, "Open in YouTube Music", "New");
    check(Page::Smart, None, "Edit rule…", "Best");
    check(Page::Activity, None, "Copy command", "Nightly sync");
}

/// A song that has everything a menu can be about, in every row of its playlist.
#[test]
fn the_whole_menu_of_a_song_is_in_sight() {
    let (_, mut harness) = start();
    for track in harness.app.browse.tracks.value.iter_mut().flatten() {
        (track.album, track.pinned) = ("Red".into(), true);
    }
    for (width, height) in [(1366, 768), (1200, 760)] {
        harness.resize(width, height);
        harness.settle();
        for row in 0..3 {
            let at = harness.all(Role::Row)[row].center();
            harness.secondary_click_at(at);
            harness.settle();
            let shown = items(&harness);
            for name in [
                "Play only this",
                "Add to",
                "Move to",
                "Go to album",
                "Fetch lyrics",
                "Edit tags…",
                "Edit lyrics…",
                "Move",
                "Let a sync remove it",
                "Remove",
            ] {
                assert!(shown.iter().any(|it| it == name), "{name} in {shown:?}");
            }
            picture(&harness, &format!("song-menu-{height}-{row}"));
            let places: Vec<_> = harness.all(Role::MenuItem).iter().map(|item| item.rect()).collect();
            let (top, bottom) = (places[0].y, places[places.len() - 1].bottom());
            assert!(
                top >= space::SMALL && bottom <= height as f32 - space::SMALL,
                "{top} to {bottom} of {height}"
            );
            harness.key(Key::Escape);
            harness.settle();
        }
    }
}
