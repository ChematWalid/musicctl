//! The sidebar, through the window.

use cpui::{Key, Shortcut};

use super::features::{answer, until_called};
use super::player::report;
use super::*;
use crate::nav::{NAV, Page};

/// `count` playlists of which the last was played last, `pinned` is pinned and nothing else was played.
fn lists(count: usize, pinned: &str) -> Value {
    let list = |i: usize| {
        let name = format!("List {i:02}");
        let (pinned, played) = (name == pinned, (i + 1 == count).then_some(9.0));
        json!({"name": name, "tracks": 3, "sort_name": name.to_lowercase(), "favourite": pinned,
               "plays": u32::from(played.is_some()), "last_played": played})
    };
    (0..count).map(list).collect()
}

fn open(lists: &Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, "list", lists.clone());
    answer(&client, "list -- ", json!([]));
    answer(&client, "list --where", json!([]));
    answer(&client, "list --playlists", lists.clone());
    harness.app.page = Page::Settings;
    harness.app.shared.stale = true;
    let count = lists.as_array().unwrap().len();
    wait(&mut harness, |gui| idle(gui) && gui.shared.known_playlists().len() == count);
    calls(&client);
    (client, harness)
}

/// The names of the playlists in the sidebar, from top to bottom.
fn rows(harness: &Harness<Gui>) -> Vec<String> {
    let mut rows: Vec<_> = harness.all(Role::Link).into_iter().collect();
    rows.sort_by(|a, b| a.rect().y.total_cmp(&b.rect().y));
    let names = rows.iter().filter_map(|row| row.name().map(str::to_owned));
    names.filter(|name| name.starts_with("List") || name.starts_with("All playlists")).collect()
}

fn about(harness: &Harness<Gui>, role: Role, name: &str) -> String {
    harness.get(role, name).node.description().unwrap_or_default().to_owned()
}

#[test]
fn every_page_is_reached_in_two_clicks() {
    let (_, mut harness) = open(&lists(3, ""));
    for page in Page::ALL {
        harness.app.page = if page == Page::Settings { Page::Stats } else { Page::Settings };
        harness.app.window.state.sidebar.open.clear();
        harness.settle();
        let item = |page| NAV.iter().flat_map(|group| group.items).find(|item| item.page == page);
        let title = NAV.iter().find(|group| group.has(page)).and_then(|group| group.title);
        match (page, item(page)) {
            (Page::Playing, None) => drop(harness.click(Role::Button, "Now playing")),
            (Page::Smart, None) => {
                harness.click(Role::Link, "Playlists");
                harness.settle();
                harness.click(Role::Button, "Rules");
            }
            (_, Some(item)) => {
                if let Some(title) = title {
                    assert!(
                        harness.find(Role::Link, item.name).is_none(),
                        "{} is in a closed group",
                        item.name
                    );
                    harness.click(Role::Button, title);
                    harness.settle();
                }
                harness.click(Role::Link, item.name);
            }
            (page, None) => panic!("nothing leads to {page:?}"),
        }
        wait(&mut harness, |gui| gui.page == page);
        let title = item(page).map(|item| item.name).filter(|_| page != Page::Tracks);
        if let Some(name) = title {
            assert!(harness.find(Role::Heading, name).is_some(), "the page is called {name} too");
        }
    }
}

#[test]
fn a_group_opens_for_its_page_and_with_the_keyboard() {
    let (_, mut harness) = open(&lists(3, ""));
    assert_eq!(about(&harness, Role::Button, "Tools"), "Closed");
    let links = harness.all(Role::Link).len();
    assert_eq!(links, 5 + 3, "five pages and the playlists");
    harness.app.page = Page::Upkeep; // as a message does
    harness.settle();
    assert_eq!(about(&harness, Role::Button, "Tools"), "Open");
    assert_eq!(about(&harness, Role::Link, "Maintenance"), "Open now");
    harness.click(Role::Button, "Tools");
    harness.settle();
    assert_eq!(about(&harness, Role::Button, "Tools"), "Closed", "also while its page is shown");
    for (key, now) in
        [(Key::Right, "Open"), (Key::Right, "Open"), (Key::Left, "Closed"), (Key::Enter, "Open")]
    {
        harness.key(key);
        harness.settle();
        assert_eq!(about(&harness, Role::Button, "Tools"), now, "{key:?}");
    }
    assert!(harness.app.window.state.sidebar.open.contains("tools"), "and it is remembered");
}

#[test]
fn running_and_failed_work_shows_on_the_closed_group_too() {
    let (client, mut harness) = open(&lists(3, ""));
    let run = |id: &str, state: &str| {
        json!({"type": "activity", "entry": {"id": id, "at": "2026-01-02T03:04:05+00:00", "origin": "timer",
            "command": "sync", "title": "Sync", "seconds": 2.0, "state": state, "kind": "task"}})
    };
    wait(&mut harness, |gui| gui.shared.activity.value.is_some());
    client.say(run("1", "running"));
    client.say(run("2", "failed"));
    wait(&mut harness, |gui| gui.shared.activity.value.as_ref().is_some_and(|runs| runs.len() == 2));
    assert_eq!(about(&harness, Role::Button, "Tools"), "Closed, 1 running, Something failed");
    open_tool(&mut harness, "Activity");
    harness.frame();
    assert_eq!(about(&harness, Role::Button, "Tools"), "Open");
    assert_eq!(about(&harness, Role::Link, "Activity"), "Open now, 1 running, Something failed");
    harness.click(Role::RadioButton, "Failed");
    harness.frame();
    harness.frame();
    assert_eq!(about(&harness, Role::Link, "Activity"), "Open now, 1 running", "it was looked at");
}

#[test]
fn ten_playlists_are_all_there_and_of_eleven_the_page_has_the_rest() {
    let (_, harness) = open(&lists(10, "List 04"));
    let shown = rows(&harness);
    assert_eq!(shown[..3], ["List 04", "List 09", "List 00"], "pinned, played last, by name");
    assert_eq!(shown.len(), 10);

    let (_, mut harness) = open(&lists(11, "List 04"));
    let shown = rows(&harness);
    assert_eq!(shown[..3], ["List 04", "List 10", "List 00"]);
    assert_eq!(shown.len(), 11);
    let all = harness.get(Role::Link, "All playlists (11)").rect().y;
    let fit = harness
        .all(Role::Link)
        .into_iter()
        .filter(|row| row.name().is_some_and(|name| name.starts_with("List")) && row.rect().bottom() <= all);
    assert!(fit.count() >= 8, "in the window as it is at first");
    harness.click(Role::Link, "All playlists (11)");
    wait(&mut harness, |gui| gui.page == Page::Playlists);
}

#[test]
fn a_playlist_is_pinned_from_its_menu() {
    let (client, mut harness) = open(&lists(3, "List 01"));
    for (list, item, call) in [
        ("List 00", "Pin to the top", "playlist pin -- List 00"),
        ("List 01", "Unpin", "playlist unpin -- List 01"),
    ] {
        harness.secondary_click(Role::Link, list);
        harness.click(Role::MenuItem, item);
        assert_eq!(until_called(&client, &mut harness, "playlist"), [call]);
    }
}

#[test]
fn what_plays_is_in_the_sidebar_whatever_was_played_before() {
    let (client, mut harness) = open(&lists(20, "List 04"));
    assert!(harness.find(Role::Link, "List 15").is_none());
    report(&client, &mut harness, json!({"source": {"kind": "playlist", "name": "List 15"}}));
    assert_eq!(rows(&harness)[..2], ["List 04", "List 15"]);
    assert_eq!(about(&harness, Role::Link, "List 15"), "Playing");
}

#[test]
fn the_pages_have_keys() {
    let (_, mut harness) = open(&lists(3, ""));
    for (key, page) in [
        ('2', Page::Tracks),
        ('3', Page::Playlists),
        ('4', Page::Discover),
        ('5', Page::Playing),
        (',', Page::Settings),
    ] {
        harness.shortcut(Shortcut::command(key));
        wait(&mut harness, |gui| gui.page == page);
    }
}

#[test]
fn a_new_smart_playlist_begins_on_the_page_of_the_playlists() {
    let (_, mut harness) = open(&lists(3, ""));
    harness.click(Role::Link, "Playlists");
    harness.settle();
    harness.click(Role::Button, "New smart playlist");
    harness.click(Role::MenuItem, "From scratch");
    wait(&mut harness, |gui| gui.page == Page::Smart && gui.model.smart.draft.is_some());
    assert_eq!(about(&harness, Role::Link, "Playlists"), "Open now", "where it belongs");
}
