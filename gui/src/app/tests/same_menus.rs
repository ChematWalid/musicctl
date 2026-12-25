//! A thing has one menu wherever it is, and its songs can be dragged from there.

use cpui::{Key, Shortcut};

use super::clickable::{now_playing, tab_to};
use super::dragging::{carry, target};
use super::features::{answer, recent, start_smart, until, until_called};
use super::player::queue;
use super::*;

fn items(harness: &Harness<Gui>) -> Vec<String> {
    harness.all(Role::MenuItem).iter().filter_map(|item| item.name().map(str::to_owned)).collect()
}

fn close_menu(harness: &mut Harness<Gui>) {
    harness.key(Key::Escape);
    harness.settle();
}

fn menu_key(harness: &mut Harness<Gui>) {
    harness.shortcut(Shortcut::parse("shift-f10").unwrap());
    harness.settle();
}

/// The rules, and the playlist that the rule "Built" filled.
fn filled() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start_smart();
    answer(&client, "list", json!([{"name": "Built", "tracks": 4, "rule": "Built", "kind": "smart"}]));
    client.say(json!({"type": "library", "playlists": null}));
    wait(&mut harness, |gui| gui.shared.known_playlists().iter().any(|list| list.name == "Built"));
    calls(&client);
    (client, harness)
}

#[test]
fn a_smart_playlist_has_one_menu_with_what_its_rule_does() {
    let (client, mut harness) = filled();
    harness.click(Role::Button, "More about Built");
    harness.settle();
    let on_rules = items(&harness);
    for item in ["Play", "Update now", "Edit rule…", "Rename…", "Delete rule…", "Delete"] {
        assert!(on_rules.contains(&item.to_owned()), "{item} in {on_rules:?}");
    }
    close_menu(&mut harness);
    let rows = harness.all(Role::Link).into_iter().filter(|it| it.name() == Some("Built"));
    let row = rows.min_by(|a, b| a.center().0.total_cmp(&b.center().0)).unwrap().center();
    harness.secondary_click_at(row);
    harness.settle();
    assert_eq!(items(&harness), on_rules, "in the sidebar");
    close_menu(&mut harness);
    harness.click(Role::Link, "Playlists");
    harness.settle();
    let card = harness.get(Role::Button, "Built").center();
    harness.secondary_click_at(card);
    harness.settle();
    assert_eq!(items(&harness), on_rules, "on the page of all");
    harness.click(Role::MenuItem, "Update now");
    let lines = until_called(&client, &mut harness, "smart refresh");
    assert!(lines.contains(&"smart refresh -- Built".to_owned()), "{lines:?}");
}

#[test]
fn a_rule_is_deleted_from_every_menu_of_its_playlist() {
    let (client, mut harness) = filled();
    harness.app.page = Page::Settings;
    harness.settle();
    harness.secondary_click(Role::Link, "Built");
    harness.click(Role::MenuItem, "Delete rule…");
    harness.settle();
    assert!(shows(&harness, "Delete the rule of Built?"));
    harness.click(Role::Button, "Delete");
    let mut called = until_called(&client, &mut harness, "smart delete");
    called.retain(|call| !["smart list", "smart starters"].contains(&call.as_str()));
    assert_eq!(called, ["smart delete -- Built"]);
}

#[test]
fn a_rule_without_a_playlist_can_be_built_from_its_menu() {
    let (_, mut harness) = filled();
    harness.click(Role::Button, "More about New");
    harness.settle();
    assert_eq!(items(&harness), ["Build and open", "Update now", "Edit rule…", "Delete rule…"]);
}

#[test]
fn all_playlists_are_sorted_from_the_menu_of_the_heading() {
    let (_, mut harness) = start();
    harness.click(Role::Button, "New or import");
    harness.settle();
    harness.click(Role::MenuItem, "Sort by");
    harness.settle();
    harness.click(Role::MenuItemCheckBox, "Songs");
    wait(&mut harness, |gui| gui.page == Page::Playlists);
    close_menu(&mut harness);
    close_menu(&mut harness);
    assert_eq!(json!(harness.app.overview.look.order), json!({"key": "tracks", "reversed": false}));
    let heading = harness.all(Role::Heading).into_iter().find(|it| it.name() == Some("Playlists"));
    let place = heading.unwrap().center();
    harness.secondary_click_at(place);
    harness.settle();
    harness.click(Role::MenuItem, "Sort by");
    harness.settle();
    harness.click(Role::MenuItemCheckBox, "Fewest songs first");
    wait(&mut harness, |gui| gui.overview.look.order.reversed);
}

#[test]
fn a_run_tells_all_that_is_known_about_it() {
    let (client, mut harness) = start();
    let run = recent("1", 3.0, "sync spotify", "Sync", "It was refused".into());
    answer(&client, "activity", json!([run]));
    harness.app.shared.activity.reload();
    open_tool(&mut harness, "Activity");
    until(&mut harness, "It was refused");
    harness.click(Role::Button, "More about Sync");
    harness.settle();
    harness.click(Role::MenuItem, "Show details");
    harness.settle();
    for text in ["musicctl sync spotify", "Timer", "Failed"] {
        assert!(shows(&harness, text), "{text}");
    }
    picture(&harness, "run-details");
    harness.click(Role::Button, "Close");
    harness.settle();
    assert!(!shows(&harness, "musicctl sync spotify"));
}

/// Drags what is at `from` to the playlist "Other", and returns the command.
fn dropped(client: &Fake, harness: &mut Harness<Gui>, from: (f32, f32)) -> String {
    calls(client);
    let to = target(harness, "Other");
    carry(harness, from, to);
    assert!(shows(harness, "Add to Other"));
    harness.release_at(to);
    until_called(client, harness, "query").remove(0)
}

#[test]
fn songs_that_a_search_finds_are_dropped_on_a_playlist() {
    let (client, mut harness) = start();
    let song = json!({"index": 1, "label": "A - Kettle", "artist": "A", "title": "Kettle", "file": "Kettle.mp3",
                      "duration": 60, "line": "", "marks": []});
    let found = json!([{"kind": "songs", "total": 1, "items": [song]}]);
    answer(&client, "search --limit=5 --group -- kettle", found);
    harness.click(Role::Link, "Library");
    wait(&mut harness, idle);
    harness.shortcut(Shortcut::command('f'));
    harness.settle();
    harness.type_text("kettle");
    harness.advance(Duration::from_millis(200));
    until(&mut harness, "1 result for “kettle”");
    let from = harness.all(Role::Row)[0].center();
    let line = dropped(&client, &mut harness, from);
    assert!(line.contains("Kettle") && line.ends_with(r#"| add -- "Other""#), "{line}");
}

#[test]
fn songs_of_the_statistics_and_of_home_are_dropped_on_a_playlist() {
    let (client, mut harness) = start();
    let top = json!({"track": "A - One", "plays": 5, "file": "One.mp3"});
    answer(&client, "stats", json!({"total_plays": 9, "top_tracks": [top.clone(), top]}));
    harness.click(Role::Link, "Statistics");
    until(&mut harness, "One");
    wait(&mut harness, |gui| !gui.shared.covers.is_loading());
    let covers = harness.all(Role::Button).into_iter().filter(|it| it.name() == Some("Play One"));
    let cover = covers.max_by(|a, b| a.center().1.total_cmp(&b.center().1)).expect("the ranking").rect();
    let line = dropped(&client, &mut harness, (cover.right() + 200.0, cover.y + 8.0));
    assert!(line.contains("One") && line.ends_with(r#"| add -- "Other""#), "{line}");

    let (client, mut harness) = super::home::home(&super::home::page(&[super::home::songs("New", 3)]));
    let from = harness.get(Role::Button, "New 1, ليل").center();
    let line = dropped(&client, &mut harness, from);
    assert!(line.contains("New 1") && line.ends_with(r#"| add -- "Other""#), "{line}");
}

fn with_details(shown: Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, "show", shown);
    harness.click(Role::Button, "Show details");
    harness.settle();
    let row = harness.all(Role::Row)[0].center();
    harness.click_at(row);
    (client, harness)
}

#[test]
fn the_playlists_in_the_details_of_a_song_are_links() {
    let song = json!({"title": "One", "artist": "A", "file": "One.mp3", "playlists": ["Mix", "Other"]});
    let (_, mut harness) = with_details(song.clone());
    wait(&mut harness, |gui| gui.browse.details.value.is_some());
    let right = |harness: &Harness<Gui>| {
        let links = harness.all(Role::Link).into_iter().filter(|it| it.name() == Some("Other"));
        links.max_by(|a, b| a.center().0.total_cmp(&b.center().0)).unwrap().center()
    };
    harness.click_at(right(&harness));
    wait(&mut harness, |gui| gui.browse.source == Source::Playlist("Other".into()));

    let (_, mut harness) = with_details(song);
    wait(&mut harness, |gui| gui.browse.details.value.is_some());
    let place = right(&harness);
    for _ in 0..80 {
        harness.key(Key::Tab);
        if harness.focused().is_some_and(|it| it.name() == Some("Other") && it.center() == place) {
            break;
        }
    }
    harness.key(Key::Enter);
    wait(&mut harness, |gui| gui.browse.source == Source::Playlist("Other".into()));
}

#[test]
fn a_song_that_is_not_in_the_library_has_no_details_but_says_so() {
    let (client, mut harness) = start();
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "UsageError", "message": "No song matches 'One.mp3'.", "exit_code": 2}});
    client.answers.lock().unwrap().push(("show".into(), refused));
    harness.click(Role::Button, "Show details");
    harness.settle();
    let row = harness.all(Role::Row)[0].center();
    harness.click_at(row);
    until(&mut harness, "No song matches");
    assert!(harness.app.browse.details.value.is_none());
}

#[test]
fn the_keyboard_opens_a_smart_playlist_and_its_menu() {
    let (_, mut harness) = filled();
    tab_to(&mut harness, "Open Built");
    harness.key(Key::Enter);
    wait(&mut harness, |gui| gui.browse.source == Source::Playlist("Built".into()));

    let (_, mut harness) = filled();
    tab_to(&mut harness, "More about Built");
    menu_key(&mut harness);
    assert!(items(&harness).contains(&"Update now".to_owned()));
}

/// Discover with the playlist "Mix" of an earlier day. Returns the title of its row too.
fn earlier_day() -> (Arc<Fake>, Harness<Gui>, String) {
    let (client, mut harness) = start();
    let day = json!({"name": "Mix", "weekday": "Monday", "made_on": "2026-12-07", "seeds": [],
                     "reason": "Because", "tracks": 20, "today": false});
    let days = json!({"due": false, "mode": "ask", "size": 20, "days": [day], "last_run": null});
    answer(&client, "recommend days", days);
    harness.app.browse.source = Source::Library;
    harness.app.daily.reload();
    harness.click(Role::Link, "Discover");
    harness.settle();
    harness.click(Role::Tab, "Each day");
    until(&mut harness, "Because");
    harness.settle();
    let buttons = harness.all(Role::Button).into_iter();
    let title =
        buttons.filter_map(|it| it.name()?.strip_prefix("Open Mon").map(|rest| format!("Mon{rest}"))).next();
    let title = title.expect("the row of the day");
    (client, harness, title)
}

#[test]
fn the_row_of_a_day_works_with_the_keyboard_and_a_right_click() {
    let (_, mut harness, title) = earlier_day();
    tab_to(&mut harness, &format!("Open {title}"));
    harness.key(Key::Enter);
    wait(&mut harness, |gui| gui.browse.source == Source::Playlist("Mix".into()));

    let (_, mut harness, title) = earlier_day();
    let row = harness.get(Role::Button, &format!("Show {title}")).center();
    harness.secondary_click_at(row);
    harness.settle();
    let by_pointer = items(&harness);
    assert!(by_pointer.contains(&"Rename…".to_owned()), "{by_pointer:?}");
    close_menu(&mut harness);
    tab_to(&mut harness, "More about Mix");
    menu_key(&mut harness);
    assert_eq!(items(&harness), by_pointer, "the same from the keyboard");
}

#[test]
fn the_keyboard_opens_an_artist_of_up_next() {
    let mut list = queue(&["One", "Two", "Three"], 1);
    (list[2]["artist"], list[2]["artists"]) = ("Near".into(), json!(["Near"]));
    let (_, mut harness) = now_playing(list);
    harness.click(Role::RadioButton, "Up next");
    harness.settle();
    for _ in 0..80 {
        harness.key(Key::Tab);
        if harness
            .focused()
            .is_some_and(|it| [Role::Table, Role::Grid, Role::ListBox].contains(&it.node.role()))
        {
            break;
        }
    }
    harness.key(Key::End);
    menu_key(&mut harness);
    harness.click(Role::MenuItem, "Go to artist");
    wait(&mut harness, |gui| matches!(&gui.browse.source, Source::Artist(_)));
}
