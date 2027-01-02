//! The page of all playlists, through the window.

use cpui::{Date, Key};

use super::features::{answer, until, until_called};
use super::*;
use crate::nav::Page;
use crate::state::library::Kind;
use crate::state::overview::View;
use crate::state::playlist_order::PlaylistKey;
use crate::state::sorting::Order;

fn list(name: &str, kind: &str) -> Value {
    json!({"name": name, "tracks": 20, "duration": 3900, "kind": kind, "sort_name": name.to_lowercase(),
           "front": ["One.mp3"], "updated": 1.0, "created": 1.0, "artists": 3})
}

fn daily(name: &str, day: Date) -> Value {
    let mut list = list(name, "daily");
    list["day"] = day.to_string().into();
    list
}

/// These are the playlists from now on. The later answers are looked at first.
pub fn are_there(client: &Fake, lists: &Value) {
    answer(client, "list", lists.clone());
    answer(client, "list -- ", json!([]));
    answer(client, "list --where", json!([]));
    answer(client, "list --playlists", lists.clone());
}

/// The page with `lists`.
pub fn open(lists: &Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    are_there(&client, lists);
    harness.app.page = Page::Playlists;
    harness.app.shared.stale = true;
    let count = lists.as_array().unwrap().len();
    wait(&mut harness, |gui| idle(gui) && gui.shared.known_playlists().len() == count);
    calls(&client);
    (client, harness)
}

/// The cards on the screen, in lines from left to right.
fn cards(harness: &Harness<Gui>) -> Vec<String> {
    let known = harness.app.shared.known_playlists();
    let mut cards: Vec<_> = harness
        .all(Role::Button)
        .into_iter()
        .filter(|it| known.iter().any(|playlist| it.name() == Some(playlist.name.as_str())))
        .map(|it| (it.rect().y as i32, it.rect().x as i32, it.name().unwrap().to_owned()))
        .collect();
    cards.sort();
    cards.into_iter().map(|(_, _, name)| name).collect()
}

fn focused(harness: &Harness<Gui>) -> Option<String> {
    harness.focused().and_then(|it| it.name().map(str::to_owned))
}

pub fn many(count: usize) -> Value {
    (0..count).map(|i| list(&format!("List {i:03}"), "own")).collect()
}

#[test]
fn enter_opens_the_menu_plays_and_arrows_move() {
    let (client, mut harness) = open(&many(300));
    let shown = cards(&harness);
    assert!((6..60).contains(&shown.len()), "only those near the screen: {}", shown.len());
    harness.click(Role::Button, "List 000");
    harness.settle();
    assert_eq!(harness.app.page, Page::Playlists, "one click only chooses");
    for (key, now) in [
        (Key::Right, "List 001"),
        (Key::Down, "List 007"),
        (Key::Left, "List 006"),
        (Key::Up, "List 000"),
        (Key::End, "List 299"),
        (Key::Home, "List 000"),
    ] {
        harness.key(key);
        harness.settle();
        assert_eq!(focused(&harness).as_deref(), Some(now), "{key:?}");
    }
    harness.shortcut(cpui::Shortcut::parse("shift-f10").unwrap());
    harness.settle();
    harness.key(Key::Enter);
    let calls = until_called(&client, &mut harness, "play");
    assert!(calls.contains(&"play --background -- List 000".to_owned()), "{calls:?}");
    harness.key(Key::Enter);
    wait(&mut harness, |gui| gui.page == Page::Tracks);
    assert_eq!(harness.app.browse.source, Source::Playlist("List 000".into()));
}

#[test]
fn a_double_click_opens() {
    let (_, mut harness) = open(&many(2));
    harness.double_click(Role::Button, "List 001");
    wait(&mut harness, |gui| gui.page == Page::Tracks);
    assert_eq!(harness.app.browse.source, Source::Playlist("List 001".into()));
}

#[test]
fn the_play_button_is_there_for_the_pointer_and_stays_under_it() {
    let mut empty = list("Empty", "own");
    empty["tracks"] = 0.into();
    let (client, mut harness) = open(&json!([empty, list("Gym", "own")]));
    assert!(shows(&harness, "No songs yet") && shows(&harness, "20 songs · 1 h 5 min"));
    for (name, calls) in [("Empty", 0), ("Gym", 1)] {
        assert!(harness.find(Role::Button, &format!("Play {name}")).is_none());
        let card = harness.get(Role::Button, name).center();
        harness.move_to(card);
        harness.settle();
        let play = harness.get(Role::Button, &format!("Play {name}")).center();
        harness.move_to(play);
        harness.settle();
        harness.click_at(play);
        harness.settle();
        for _ in 0..20 {
            harness.frame();
            std::thread::sleep(Duration::from_millis(5));
        }
        let plays = client.calls.lock().unwrap().iter().filter(|line| line.starts_with("play --")).count();
        assert_eq!(plays, calls, "{name}");
    }
}

/// It can be asked with the keyboard, from the card.
#[test]
fn the_menu_of_a_card_is_that_of_the_playlist() {
    let mut smart = list("Fresh", "smart");
    smart["rule"] = "Fresh".into();
    let (client, mut harness) = open(&json!([smart, list("Gym", "own")]));
    answer(&client, "smart list", json!([{"name": "Fresh", "tracks": 20, "limit": 7}]));
    harness.app.model.smart.reload();
    let gym = harness.get(Role::Button, "Gym").center();
    harness.secondary_click_at(gym);
    assert!(harness.find(Role::MenuItem, "Edit rule…").is_none(), "no rule fills it");
    harness.click(Role::MenuItem, "Shuffle the order");
    until_called(&client, &mut harness, "shuffle -- Gym");

    harness.click(Role::Button, "Fresh");
    harness.settle();
    harness.shortcut(cpui::Shortcut::parse("shift-f10").unwrap());
    harness.settle();
    harness.click(Role::MenuItem, "Edit rule…");
    wait(&mut harness, |gui| gui.page == Page::Smart && gui.model.smart.draft.is_some());
    let draft = harness.app.model.smart.draft.as_ref().unwrap();
    assert_eq!((draft.rule.name.as_str(), draft.rule.limit, draft.is_new), ("Fresh", 7, false));
}

/// The table compares all of them.
#[test]
fn each_day_has_a_card_and_today_is_first_and_larger() {
    let today = Date::today();
    let lists = json!([
        daily("A Recommendation", today.add_days(-2)),
        daily("B Recommendation", today),
        daily("C Recommendation", today.add_days(-1)),
        list("Alone", "own")
    ]);
    let (_, mut harness) = open(&lists);
    assert_eq!(cards(&harness), ["B Recommendation", "C Recommendation", "A Recommendation", "Alone"]);
    let width = |harness: &Harness<Gui>, name: &str| harness.get(Role::Button, name).rect().w;
    assert!(width(&harness, "B Recommendation") > 1.9 * width(&harness, "C Recommendation"));
    let yesterday = crate::text::long_day(&today.add_days(-1).to_string());
    for text in ["Made for you", "Your playlists", "Today", yesterday.as_str()] {
        assert!(shows(&harness, text), "{text}");
    }
    harness.click(Role::RadioButton, "Table");
    harness.settle();
    assert_eq!(harness.all(Role::Row).len(), 4);
}

#[test]
fn without_a_playlist_for_today_none_is_larger() {
    let (_, harness) = open(&json!([daily("B", Date::today().add_days(-3)), list("Alone", "own")]));
    assert!(!shows(&harness, "Today"));
    let width = |name| harness.get(Role::Button, name).rect().w;
    assert_eq!(width("B"), width("Alone"));
}

#[test]
fn filters_narrow_the_page_and_can_be_cleared() {
    let (_, mut harness) = open(&json!([list("Gym", "own"), list("Jazz", "smart"), list("ليل", "own")]));
    harness.click(Role::TextInput, "Filter by name");
    harness.type_text("ja");
    harness.settle();
    assert_eq!(cards(&harness), ["Jazz"]);
    harness.type_text("q");
    harness.settle();
    assert!(shows(&harness, "No playlist is called “jaq”"));
    harness.click(Role::Button, "Clear the filter");
    harness.settle();
    assert_eq!(cards(&harness).len(), 3);

    harness.click(Role::RadioButton, "Mine");
    harness.settle();
    assert_eq!(cards(&harness), ["Gym", "ليل"]);
    harness.click(Role::RadioButton, "Daily");
    harness.settle();
    assert!(shows(&harness, "A new playlist each day?"));
    harness.click(Role::RadioButton, "Followed");
    harness.settle();
    assert!(shows(&harness, "No playlist is copied from a service yet"));
    harness.click(Role::Button, "Show all playlists");
    harness.settle();
    assert_eq!((harness.app.overview.kind, cards(&harness).len()), (None::<Kind>, 3));
}

#[test]
fn the_page_does_not_wait_for_the_plays() {
    let (client, mut harness) = open(&json!([list("Gym", "own"), list("Jazz", "own"), list("Old", "own")]));
    let mut lists = json!([list("Gym", "own"), list("Jazz", "own"), list("Old", "own")]);
    for (i, plays) in [3, 142, 0].into_iter().enumerate() {
        lists[i]["plays"] = plays.into();
        if plays > 0 {
            lists[i]["last_played"] = (1e9 + f64::from(plays)).into();
        }
    }
    answer(&client, "list --playlists --with=plays", lists);
    assert!(!shows(&harness, "142 plays"), "the page came without them");
    harness.app.overview.plays.reload();
    harness.app.overview.look.order = Order { key: PlaylistKey::Plays, reversed: false };
    until(&mut harness, "142 plays");
    assert_eq!(cards(&harness), ["Jazz", "Gym", "Old"]);
    assert!(shows(&harness, "Never played"));
    harness.app.overview.look.order = Order { key: PlaylistKey::LastPlayed, reversed: true };
    harness.settle();
    assert_eq!(cards(&harness), ["Gym", "Jazz", "Old"], "what was never played is last both ways");
}

/// The arrow moves in the menu, not in the table.
#[test]
fn the_table_sorts_opens_and_plays() {
    let mut long = list("Long", "own");
    long["duration"] = 90_000.into();
    long["missing"] = 2.into();
    let (client, mut harness) = open(&json!([list("Gym", "own"), long]));
    harness.click(Role::RadioButton, "Table");
    harness.settle();
    assert!(shows(&harness, "2 songs without a file"));
    let rows = |harness: &Harness<Gui>| {
        let mut names: Vec<_> = ["Gym", "Long"]
            .into_iter()
            .map(|name| {
                let labels = harness
                    .all(Role::Label)
                    .into_iter()
                    .filter(|it| it.name() == Some(name) && it.rect().x > size::SIDEBAR);
                (labels.map(|it| it.rect().y as i32).max().unwrap(), name)
            })
            .collect();
        names.sort_unstable();
        names.into_iter().map(|(_, name)| name).collect::<Vec<_>>()
    };
    for (reversed, order) in [(false, ["Gym", "Long"]), (true, ["Long", "Gym"]), (false, ["Gym", "Long"])] {
        harness.click(Role::ColumnHeader, "Playing time");
        harness.settle();
        assert_eq!(harness.app.overview.look.order, Order { key: PlaylistKey::Duration, reversed });
        assert_eq!(rows(&harness), order);
    }
    assert_eq!(harness.app.window.state.playlists.view, View::Table, "it is remembered");

    let last = harness.all(Role::Row).last().unwrap().center();
    harness.click_at(last);
    harness.settle();
    harness.click(Role::Button, "Play Long");
    until_called(&client, &mut harness, "play --background -- Long");
    harness.secondary_click_at(last);
    harness.key(Key::Up);
    harness.settle();
    harness.click(Role::MenuItem, "Remove duplicates");
    until_called(&client, &mut harness, "dedupe -- Long");
    harness.click_at(last);
    harness.click_at(last);
    wait(&mut harness, |gui| gui.page == Page::Tracks);
    assert_eq!(harness.app.browse.source, Source::Playlist("Long".into()));
}

#[test]
fn without_playlists_the_page_says_how_to_begin() {
    let (_, mut harness) = open(&json!([]));
    assert!(shows(&harness, "No playlists yet"));
    harness.get(Role::Button, "Import");
    harness.click(Role::Button, "New playlist");
    harness.settle();
    harness.key(Key::Escape);
    harness.settle();
    harness.click(Role::Button, "Connect Spotify or YouTube Music");
    wait(&mut harness, |gui| gui.page == Page::Settings);
}

#[test]
fn a_playlist_may_go_while_the_page_is_open() {
    let (client, mut harness) = open(&many(3));
    harness.click(Role::Button, "List 002");
    harness.settle();
    answer(&client, "list", many(1));
    answer(&client, "list -- ", json!([]));
    answer(&client, "list --where", json!([]));
    client.say(json!({"type": "library"}));
    wait(&mut harness, |gui| idle(gui) && gui.shared.known_playlists().len() == 1);
    assert_eq!(cards(&harness), ["List 000"]);
}

#[test]
fn the_page_fits_into_the_smallest_window() {
    let (_, mut harness) =
        open(&json!([list("Gym", "own"), list("A", "own"), list("B", "own"), list("C", "own")]));
    for (width, height) in [(900, 480), (1200, 760)] {
        harness.resize(width, height);
        harness.settle();
        for name in ["Gym", "C"] {
            let rect = harness.get(Role::Button, name).rect();
            assert!(rect.x + rect.w <= width as f32 && rect.y < height as f32, "{name}: {rect:?}");
        }
        let line = |name| harness.get(Role::Button, name).rect().y;
        assert_eq!(line("Gym"), line("A"), "four beside each other");
        let followed = harness.get(Role::RadioButton, "Followed").rect();
        assert!(followed.x + followed.w <= width as f32, "{followed:?}");
    }
}

#[test]
fn the_play_button_of_an_empty_playlist_rests_under_the_pointer_in_the_table() {
    let mut empty = list("Empty", "own");
    empty["tracks"] = 0.into();
    let (_, mut harness) = open(&json!([empty, list("Gym", "own")]));
    harness.click(Role::RadioButton, "Table");
    harness.settle();
    let row = harness.all(Role::Row).into_iter().min_by_key(|it| it.rect().y as i32).unwrap().center();
    harness.move_to(row);
    harness.settle();
    let play = harness.get(Role::Button, "Play Empty").center();
    harness.move_to(play);
    for _ in 0..4 {
        harness.settle();
        harness.get(Role::Button, "Play Empty");
        harness.frame();
    }
}

#[test]
fn a_missing_playlist_for_today_can_be_made_there() {
    let yesterday = Date::today().add_days(-1);
    let (client, mut harness) = open(&json!([daily("B Recommendation", yesterday), list("Alone", "own")]));
    let day =
        json!({"name": "B Recommendation", "weekday": "B", "made_on": yesterday.to_string(), "tracks": 20});
    answer(&client, "recommend days", json!({"due": true, "mode": "ask", "size": 20, "days": [day]}));
    harness.app.daily.reload();
    until(&mut harness, "Today's playlist is not made yet");
    let y = |name| harness.get(Role::Button, name).rect().y;
    assert!(y("Make today's playlist") < y("B Recommendation"), "it comes first");
    harness.click(Role::RadioButton, "Smart");
    harness.settle();
    assert!(harness.find(Role::Button, "Make today's playlist").is_none());
    harness.click(Role::RadioButton, "All");
    harness.settle();
    harness.click(Role::Button, "Make today's playlist");
    until_called(&client, &mut harness, "recommend --daily --if-due");
}

#[test]
fn back_leads_to_the_same_place_among_the_cards_and_in_the_table() {
    let (_, mut harness) = open(&many(300));
    for view in ["Cards", "Table"] {
        harness.click(Role::RadioButton, view);
        harness.settle();
        harness.scroll_at((700.0, 500.0), 0.0, 1500.0);
        harness.settle();
        let place = harness.app.shared.here.scrolled;
        assert_ne!(place, crate::state::trail::Scrolled::default());
        harness.click(Role::Link, "Settings");
        harness.settle();
        harness.shortcut(cpui::Shortcut::parse("alt-left").unwrap());
        harness.settle();
        assert_eq!((harness.app.page, harness.app.shared.here.scrolled), (Page::Playlists, place), "{view}");
    }
}
