//! Every page: the player bar stays whole, and the keyboard reaches every control.

use std::collections::BTreeSet;

use cpui::{Key, Shortcut};

use super::features::{answer, recent};
use super::home::{page as home_page, songs};
use super::*;

const PAGES: [Page; 13] = [
    Page::Home,
    Page::Tracks,
    Page::Playlists,
    Page::Playing,
    Page::Discover,
    Page::Stats,
    Page::Smart,
    Page::Activity,
    Page::Settings,
    Page::Query,
    Page::Services,
    Page::Upkeep,
    Page::Programs,
];

const CONTROLS: [Role; 11] = [
    Role::Button,
    Role::Link,
    Role::Tab,
    Role::TextInput,
    Role::CheckBox,
    Role::RadioButton,
    Role::Slider,
    Role::ComboBox,
    Role::Switch,
    Role::SpinButton,
    Role::SearchInput,
];

/// More than any page has.
const STOPS: usize = 160;
/// More than any group has.
const GROUP: usize = 12;

/// How the keyboard does what a control does that it does not stop at.
enum Way {
    /// Another control, which it stops at.
    Same(&'static str),
    /// An item in the menu of what begins with this name, or of the first row of the list.
    Menu(&'static str, &'static str),
}

/// What the name of a group of the settings ends with; the arrows go up and down in their list.
const OF_SETTINGS: &str = " settings";

const ROWS: &str = "Table";
const ARTIST: &str = "Go to artist";

const OTHER_WAYS: [(Page, &str, Way); 10] = [
    (Page::Home, "Link ليل", Way::Menu("Button On repeat", ARTIST)),
    (Page::Home, "Button Next: On repeat", Way::Same("Button On repeat 5, ليل")),
    (Page::Home, "Button Next: New", Way::Same("Button New 5, ليل")),
    (Page::Tracks, "Link A", Way::Menu(ROWS, ARTIST)),
    (Page::Tracks, "Button Drag One", Way::Menu(ROWS, "Move")),
    (Page::Tracks, "Button Drag Two", Way::Menu(ROWS, "Move")),
    (Page::Discover, "Link A", Way::Menu(ROWS, ARTIST)),
    (Page::Discover, "Button Play A - First", Way::Same("Button Preview: A - First")),
    (Page::Discover, "Button Play A - Second", Way::Same("Button Preview: A - Second")),
    (Page::Smart, "Button Show Mix", Way::Same("Link Mix")),
];

fn filled() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    let song = |title: &str| {
        json!({"artist": "A", "title": title, "url": format!("https://youtu.be/{title}"), "video_id": title,
            "seed": "A - One", "duration": 185, "file": null, "cover": null})
    };
    answer(&client, "recommend last", json!({"recommendations": [song("First"), song("Second")]}));
    answer(&client, "home", home_page(&[songs("On repeat", 6), songs("New", 6)]));
    let top = json!({"track": "A - One", "plays": 5, "file": "One.mp3"});
    answer(&client, "stats", json!({"total_plays": 9, "top_tracks": [top.clone(), top]}));
    let run = |id: &str| recent(id, 0.1, "playlist drop -- Mix 1", "Removed from Mix", Value::Null);
    answer(&client, "activity", json!([run("1"), run("2")]));
    harness.app.model.home.reload();
    harness.app.shared.activity.reload();
    prepare(&client, &mut harness);
    (client, harness)
}

fn prepare(client: &Arc<Fake>, harness: &mut Harness<Gui>) {
    answer(client, "smart list", json!([{"name": "Mix", "tracks": 4, "built": true}]));
    answer(client, "auth status", json!([]));
    harness.app.page = Page::Settings;
    harness.settle();
    play(client, harness, "One.mp3", 20.0);
}

fn show(harness: &mut Harness<Gui>, page: Page) {
    harness.app.page = page;
    harness.settle();
    wait(harness, |gui| !gui.shared.covers.is_loading());
    harness.settle();
}

#[test]
fn the_player_bar_is_whole_on_every_page_of_the_smallest_window() {
    let (client, mut empty) = start();
    prepare(&client, &mut empty);
    let (_, full) = filled();
    for mut harness in [empty, full] {
        let (width, height) = size::WINDOW_MIN;
        harness.resize(width as u32, height as u32);
        for page in PAGES {
            show(&mut harness, page);
            let bar = harness.get(Role::Button, "Now playing").rect();
            assert!(bar.bottom() <= height, "{page:?}: the bar ends at {}", bar.bottom());
            assert!(bar.y >= height - size::PLAYER_BAR, "{page:?}: the bar begins at {}", bar.y);
        }
    }
}

fn label(role: Role, name: Option<&str>) -> String {
    format!("{role:?} {}", name.unwrap_or_default())
}

fn focused(harness: &Harness<Gui>) -> Option<String> {
    harness.focused().map(|it| label(it.node.role(), it.name()))
}

fn controls(harness: &Harness<Gui>) -> BTreeSet<String> {
    let all = CONTROLS.iter().flat_map(|&role| harness.all(role).into_iter().map(move |it| (role, it)));
    all.filter(|(_, it)| !it.node.is_disabled() && it.rect().h > 0.0)
        .map(|(role, it)| label(role, it.name()))
        .collect()
}

/// Goes on with Tab until it is where it began, and calls `at` at each stop.
fn walk(harness: &mut Harness<Gui>, mut at: impl FnMut(&mut Harness<Gui>, Role)) {
    let mut first = None;
    for _ in 0..STOPS {
        harness.key(Key::Tab);
        let stop = harness.focused().map(|it| (it.node.role(), it.rect(), it.name().map(str::to_owned)));
        if let Some(stop) = stop {
            if first.as_ref() == Some(&stop) {
                return;
            }
            at(harness, stop.0);
            first.get_or_insert(stop);
        }
    }
}

fn by_tab(harness: &mut Harness<Gui>) -> BTreeSet<String> {
    let mut stops = BTreeSet::new();
    walk(harness, |harness, _| stops.extend(focused(harness)));
    stops
}

/// What the arrows go to from what Tab stops at.
fn by_arrows(harness: &mut Harness<Gui>) -> BTreeSet<String> {
    let mut reached = BTreeSet::new();
    walk(harness, |harness, role| {
        let is_group = |it: &str| role == Role::Link && it.ends_with(OF_SETTINGS);
        let is_group = harness.focused().and_then(|it| it.name().map(is_group)).unwrap_or(false);
        if !is_group && !matches!(role, Role::Button | Role::RadioButton | Role::Tab | Role::TabList) {
            return;
        }
        let on = if is_group { Key::Down } else { Key::Right };
        for _ in 0..GROUP {
            harness.key(on);
            let chosen =
                harness.all(Role::Tab).into_iter().filter(|tab| tab.node.is_selected() == Some(true));
            let chosen = chosen.map(|tab| label(Role::Tab, tab.name()));
            let before = reached.len();
            reached.extend(chosen.chain(focused(harness)));
            if reached.len() == before {
                break;
            }
        }
    });
    reached
}

/// Whether the menu of `place` has `item`.
fn menu_has(harness: &mut Harness<Gui>, place: &str, item: &str) -> bool {
    for _ in 0..STOPS {
        harness.key(Key::Tab);
        if focused(harness).is_some_and(|name| name.starts_with(place)) {
            break;
        }
    }
    if place == ROWS {
        harness.key(Key::Down);
    }
    harness.shortcut(Shortcut::parse("shift-f10").unwrap());
    harness.settle();
    let found = harness.find(Role::MenuItem, item).is_some();
    harness.key(Key::Escape);
    harness.settle();
    found
}

/// Whether another control or a menu does the same, and the keyboard gets there.
fn is_done_elsewhere(harness: &mut Harness<Gui>, way: &Way, reached: &BTreeSet<String>) -> bool {
    match way {
        Way::Same(other) => reached.contains(*other),
        Way::Menu(place, item) => menu_has(harness, place, item),
    }
}

/// What of `page` the keyboard does not reach.
fn out_of_reach(harness: &mut Harness<Gui>, page: Page) -> BTreeSet<String> {
    show(harness, page);
    let mut left = controls(harness);
    let mut reached = by_tab(harness);
    let (menus, same): (Vec<_>, Vec<_>) =
        OTHER_WAYS.iter().filter(|(on, ..)| *on == page).partition(|(.., way)| matches!(way, Way::Menu(..)));
    for (_, name, way) in menus {
        if is_done_elsewhere(harness, way, &reached) {
            left.remove(*name);
        }
    }
    if left.iter().any(|name| !reached.contains(name)) {
        show(harness, page);
        reached.extend(by_arrows(harness));
    }
    for (_, name, way) in same {
        if is_done_elsewhere(harness, way, &reached) {
            left.remove(*name);
        }
    }
    left.retain(|name| !reached.contains(name));
    left
}

#[test]
fn the_keyboard_reaches_every_control_of_every_group_of_the_settings() {
    let (_client, mut harness) = filled();
    show(&mut harness, Page::Settings);
    harness.app.themes.filter.words = "Dracula".into();
    let groups = harness.app.shared.options.value.as_ref().unwrap().groups.clone();
    for group in groups {
        super::settings::open_group(&mut harness, &group.name);
        let mut left = controls(&harness);
        let mut reached = by_tab(&mut harness);
        if group.has("gui.theme") {
            super::settings::open_group(&mut harness, &group.name);
            reached.extend(by_arrows(&mut harness));
            assert!(left.contains("Button Theme Dracula"));
        }
        if reached.iter().any(|name| name.starts_with("ComboBox ")) {
            left.remove("Button Clear");
        }
        left.retain(|name| !reached.contains(name) && !name.ends_with(OF_SETTINGS));
        assert!(left.is_empty(), "{}: the keyboard does not reach {left:?}", group.name);
    }
}

/// The settings have a test of their own, which opens each group.
#[test]
fn the_keyboard_reaches_every_control_of_every_page() {
    let (_client, mut harness) = filled();
    let left: Vec<_> = PAGES
        .into_iter()
        .filter(|page| *page != Page::Settings)
        .map(|page| (page, out_of_reach(&mut harness, page)))
        .filter(|(_, left)| !left.is_empty())
        .collect();
    assert!(left.is_empty(), "the keyboard does not reach {left:?}");
}

/// Without lyrics the cover has the whole page, and must not lie above the choice.
#[test]
fn what_is_beside_the_cover_is_chosen_with_a_click_and_with_the_arrows() {
    let (_client, mut harness) = filled();
    show(&mut harness, Page::Playing);
    let chosen = |harness: &Harness<Gui>| {
        let all = harness.all(Role::RadioButton).into_iter();
        all.filter(|it| it.node.toggled() == Some(cpui::accesskit::Toggled::True))
            .find_map(|it| it.name().map(str::to_owned))
    };
    for name in ["Up next", "Lyrics"] {
        harness.click(Role::RadioButton, name);
        harness.settle();
        assert_eq!(chosen(&harness).as_deref(), Some(name));
    }
    for (key, name) in [(Key::Right, "Up next"), (Key::Left, "Lyrics")] {
        harness.key(key);
        harness.settle();
        assert_eq!(chosen(&harness).as_deref(), Some(name));
        assert_eq!(focused(&harness), Some(format!("RadioButton {name}")));
    }
}
