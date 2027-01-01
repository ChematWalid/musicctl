//! The sidebar, through the window.

use cpui::{Key, Shortcut};

use super::clickable::tab_to;
use super::features::{answer, until_called};
use super::player::report;
use super::*;
use crate::look::Brightness;
use crate::nav::{NAV, Page};
use crate::theme::space;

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

/// Home has no title: it greets.
#[test]
fn every_page_is_reached_in_two_clicks() {
    let (_, mut harness) = open(&lists(3, ""));
    harness.resize(1200, 1000);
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
                harness.click(Role::Button, "Smart playlists");
            }
            (Page::Setup | Page::Programs, None) => {
                harness.click(Role::Link, "Settings");
                harness.settle();
                settings::open_group(&mut harness, "Library");
                harness.settle();
                let button = if page == Page::Setup { "Run the setup again" } else { "Show the programs" };
                harness.click(Role::Button, button);
            }
            (Page::Year, None) => {
                harness.click(Role::Link, "Statistics");
                harness.settle();
                harness.click(Role::Button, "Your year");
            }
            (Page::Artists | Page::Albums, None) => {
                harness.click(Role::Link, "Library");
                harness.settle();
                harness.click(Role::RadioButton, page.name());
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
        let title = item(page).map(|item| item.name).filter(|_| ![Page::Tracks, Page::Home].contains(&page));
        if let Some(name) = title {
            assert!(harness.find(Role::Heading, name).is_some(), "the page is called {name} too");
        }
    }
}

/// The page is opened as a message does it.
#[test]
fn a_group_opens_for_its_page_and_with_the_keyboard() {
    let (_, mut harness) = open(&lists(3, ""));
    assert_eq!(about(&harness, Role::Button, "Tools"), "Closed");
    let is_group = |name: Option<&str>| name.is_some_and(|name| name.ends_with(" settings"));
    let links = harness.all(Role::Link).iter().filter(|it| !is_group(it.name())).count();
    assert_eq!(links, 6 + 3, "six pages and the playlists");
    harness.app.page = Page::Upkeep;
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
    let faded = harness.get(Role::Button, "Tools").rect().y - space::LARGE - 2.0 * space::SNUG;
    let whole = |row: &str| harness.get(Role::Link, row).rect().bottom() <= faded;
    assert!(shown[..7].iter().all(|row| whole(row)), "seven are whole in the window as it is at first");
    tab_to(&mut harness, "All playlists (11)");
    harness.key(Key::Enter);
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

fn width_of(harness: &Harness<Gui>) -> f32 {
    harness.get(Role::Splitter, "Width of the sidebar").rect().right()
}

/// All that was there is there, with its name.
#[test]
fn the_sidebar_becomes_a_rail_with_a_key_and_with_its_button() {
    let (_, mut harness) = open(&lists(3, ""));
    assert_eq!(width_of(&harness), size::SIDEBAR);
    harness.shortcut(Shortcut::command('b'));
    harness.settle();
    assert_eq!(width_of(&harness), size::RAIL);
    for name in ["Library", "Playlists", "Discover", "Statistics", "Settings", "List 00", "List 02"] {
        let rect = harness.get(Role::Link, name).rect();
        assert!(rect.w >= size::HIT && rect.h >= size::HIT, "{name} is easy to hit: {rect:?}");
    }
    harness.click(Role::Button, "Open the sidebar");
    harness.settle();
    assert_eq!(width_of(&harness), size::SIDEBAR);
    assert!(!harness.app.window.state.sidebar.collapsed);
}

/// Wide with room for it, only its letter in the rail, and each in the colours for a light and a dark theme.
#[test]
fn the_logo_follows_the_window_and_the_theme() {
    let (_, mut harness) = open(&lists(3, ""));
    for (window, side) in [(1200, size::SIDEBAR), (size::WINDOW_MIN.0 as u32, size::RAIL)] {
        harness.resize(window, 760);
        let mut seen = Vec::new();
        for look in [Brightness::Light, Brightness::Dark] {
            harness.app.window.state.look.brightness = look;
            harness.settle();
            let logo = harness.get(Role::Image, "Tarab").rect();
            assert!(logo.x >= 0.0 && logo.right() < side, "it is inside the sidebar: {logo:?}");
            assert_eq!(logo.w > 2.0 * logo.h, window == 1200, "{logo:?}");
            let shot = harness.snapshot();
            let row = shot.width as usize * (logo.y + logo.h / 2.0) as usize;
            seen.push(shot.pixels[row..row + side as usize].to_vec());
            picture(&harness, &format!("logo-{window}-{look:?}"));
        }
        assert!(seen[0] != seen[1], "the theme changes it");
    }
}

#[test]
fn the_rail_names_what_it_shows_and_opens_the_tools_as_a_menu() {
    let (client, mut harness) = open(&lists(3, ""));
    harness.app.window.state.sidebar.collapsed = true;
    harness.settle();
    assert!(!shows(&harness, "Discover (Ctrl+4)"));
    harness.hover(Role::Link, "Discover");
    harness.advance(Duration::from_millis(500));
    let tip = |harness: &Harness<Gui>, text| harness.all(Role::Tooltip).len() == 1 && shows(harness, text);
    assert!(tip(&harness, "Discover (Ctrl+4)"));
    harness.hover(Role::Link, "List 01");
    harness.advance(Duration::from_millis(500));
    assert!(tip(&harness, "List 01"));

    harness.click(Role::Button, "Tools");
    harness.settle();
    harness.click(Role::MenuItem, "Maintenance");
    wait(&mut harness, |gui| gui.page == Page::Upkeep);
    harness.secondary_click(Role::Link, "List 01");
    harness.click(Role::MenuItem, "Pin to the top");
    assert_eq!(until_called(&client, &mut harness, "playlist"), ["playlist pin -- List 01"]);
}

#[test]
fn the_keyboard_stays_where_it_is_when_the_form_changes() {
    let (_, mut harness) = open(&lists(3, ""));
    let focused = |harness: &Harness<Gui>| harness.focused().and_then(|it| it.name().map(str::to_owned));
    for (role, name) in [(Role::Link, "Discover"), (Role::Link, "List 01"), (Role::Button, "Tools")] {
        harness.click(role, name);
        harness.settle();
        for _ in 0..2 {
            harness.shortcut(Shortcut::command('b'));
            harness.settle();
            assert_eq!(focused(&harness).as_deref(), Some(name));
        }
    }
}

#[test]
fn the_edge_is_dragged_and_far_to_the_left_it_snaps() {
    let (_, mut harness) = open(&lists(3, ""));
    let drag = |harness: &mut Harness<Gui>, to: f32| {
        let edge = harness.get(Role::Splitter, "Width of the sidebar").center();
        harness.drag_at(edge, (to, edge.1));
        harness.settle();
    };
    drag(&mut harness, 300.0);
    assert_eq!(width_of(&harness), 300.0);
    drag(&mut harness, 600.0);
    assert_eq!(width_of(&harness), size::SIDEBAR_MAX);
    drag(&mut harness, 100.0);
    assert_eq!(width_of(&harness), size::RAIL);
    drag(&mut harness, 200.0);
    assert_eq!(width_of(&harness), 200.0);
    harness.double_click(Role::Splitter, "Width of the sidebar");
    harness.settle();
    assert_eq!(width_of(&harness), size::SIDEBAR);
    for (key, width) in [(Key::End, 360.0), (Key::Left, 344.0), (Key::Home, 180.0)] {
        harness.key(key);
        harness.settle();
        assert_eq!(width_of(&harness), width, "{key:?}");
    }
}

/// The group opens in place, and leaves the rest there.
#[test]
fn a_narrow_window_has_a_rail_and_opens_the_rest_over_the_page() {
    let (_, mut harness) = open(&lists(3, ""));
    harness.resize(size::WINDOW_MIN.0, 760);
    harness.settle();
    assert!(harness.find(Role::Button, "Open the sidebar").is_some());
    assert!(!harness.app.window.state.sidebar.collapsed, "that was not the user's wish");
    harness.shortcut(Shortcut::command('b'));
    harness.settle();
    harness.click(Role::Button, "Tools");
    harness.settle();
    harness.click(Role::Link, "Query");
    wait(&mut harness, |gui| gui.page == Page::Query);
    assert!(harness.find(Role::Link, "Query").is_none(), "a choice closes it");
    harness.shortcut(Shortcut::command('b'));
    harness.settle();
    assert!(harness.find(Role::Link, "Query").is_some());
    harness.key(Key::Escape);
    harness.settle();
    assert!(harness.find(Role::Link, "Query").is_none());
    harness.resize(1200, 760);
    harness.settle();
    assert_eq!(width_of(&harness), size::SIDEBAR, "with room it is back");
}

#[test]
fn the_form_goes_by_the_wish_and_by_the_room() {
    use crate::app::layout::sidebar_form;
    use crate::components::sidebar::SidebarForm::{Full, Rail};
    use crate::state::sidebar::SidebarState;
    let open = SidebarState { width: 300.0, ..SidebarState::default() };
    let collapsed = SidebarState { collapsed: true, ..open.clone() };
    for (width, form) in [(899.0, Rail), (999.0, Rail), (1000.0, Full(300.0))] {
        assert_eq!(sidebar_form(width, &open), form, "{width}");
        assert_eq!(sidebar_form(width, &collapsed), Rail, "{width}");
    }
}
