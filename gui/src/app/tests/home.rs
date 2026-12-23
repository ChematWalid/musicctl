//! The start page.

use cpui::{Key, Shortcut};

use super::daily::filled;
use super::features::{answer, until, until_called};
use super::player::report;
use super::suggestions::{hold, job};
use super::*;
use crate::text::now;

fn song(title: &str) -> Value {
    json!({"title": title, "artist": "ليل", "file": format!("{title}.mp3"), "label": format!("ليل - {title}")})
}

fn suggestion(i: usize) -> Value {
    json!({"artist": "New", "title": format!("Found {i}"), "url": format!("https://youtu.be/{i:011}"),
           "seed": "A - One"})
}

fn section(id: &str, kind: &str, items: &Value) -> Value {
    json!({"id": id, "title": id, "kind": kind, "items": items, "reason": "", "made": null, "asks": false})
}

fn songs(id: &str, count: usize) -> Value {
    section(id, "songs", &(0..count).map(|i| song(&format!("{id} {i}"))).collect())
}

fn found(count: usize, age: f64) -> Value {
    let mut section = section("Recommended", "recommendations", &(0..count).map(suggestion).collect());
    section["made"] = json!(now() - age);
    section
}

fn page(sections: &[Value]) -> Value {
    json!({"greeting": "Good evening", "songs": 40, "plays": 9, "sections": sections})
}

/// Home when `musicctl home` says `page`.
fn home(page: &Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, "home", page.clone());
    let all: Value = (0..15).map(suggestion).collect();
    answer(&client, "recommend last", json!({"recommendations": all}));
    harness.app.suggestions.reload();
    harness.app.model.home.reload();
    harness.app.page = Page::Home;
    for _ in 0..500 {
        harness.frame();
        let model = &harness.app.model;
        if model.home.page.value.is_some() && !model.home.page.loading && !model.suggestions.found.loading {
            harness.frame();
            calls(&client);
            return (client, harness);
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    panic!("never read");
}

fn focused(harness: &Harness<Gui>) -> String {
    harness.focused().and_then(|it| it.name().map(str::to_owned)).unwrap_or_default()
}

/// Presses Tab until the keyboard is on `name`.
fn tab_to(harness: &mut Harness<Gui>, name: &str) {
    for _ in 0..60 {
        if focused(harness) == name {
            return;
        }
        harness.key(Key::Tab);
        harness.frame();
    }
    panic!("Tab never gets to {name}");
}

#[test]
fn the_window_opens_on_home_and_the_first_key_leads_there() {
    assert_eq!(Window::default().state.page, Page::Home);
    let (_, mut harness) = home(&page(&[songs("On repeat", 3)]));
    assert!(harness.find(Role::Heading, "Good evening").is_some());
    harness.app.page = Page::Stats;
    harness.settle();
    harness.shortcut(Shortcut::parse("mod-1").unwrap());
    harness.settle();
    assert_eq!(harness.app.page, Page::Home);
}

#[test]
fn a_song_plays_with_the_rest_of_its_section() {
    let (client, mut harness) = home(&page(&[songs("on_repeat", 3)]));
    harness.settle();
    let card = harness.get(Role::Button, "on_repeat 1, ليل").center();
    harness.move_to(card);
    harness.settle();
    harness.click(Role::Button, "Play: on_repeat 1");
    let lines = until_called(&client, &mut harness, "query");
    let play = r#"query -- home "on_repeat" | play --background --start 2 --song "on_repeat 1.mp3""#;
    assert_eq!(lines[0], play);

    report(&client, &mut harness, json!({"state": "playing", "player": "mpv", "file": "on_repeat 1.mp3"}));
    let about =
        harness.get(Role::Button, "on_repeat 1, ليل").node.description().unwrap_or_default().to_owned();
    assert!(about.starts_with("Plays now."), "{about}");
}

#[test]
fn tab_stops_once_in_each_row_and_the_arrows_go_on() {
    let (client, mut harness) =
        home(&page(&[songs("A", 12), section("X", "holograms", &json!([1])), songs("B", 2)]));
    harness.settle();
    tab_to(&mut harness, "A 0, ليل");
    harness.key(Key::Right);
    harness.settle();
    assert_eq!(focused(&harness), "A 1, ليل");
    harness.key(Key::End);
    harness.settle();
    assert_eq!(focused(&harness), "A 11, ليل");
    let (card, window) = (harness.get(Role::Button, "A 11, ليل").rect(), 1200.0);
    assert!(card.x > 0.0 && card.right() <= window, "it is scrolled into view: {card:?}");
    harness.key(Key::Down);
    harness.settle();
    assert_eq!(focused(&harness), "B 0, ليل", "past what is unknown");
    harness.key(Key::Up);
    harness.settle();
    assert_eq!(focused(&harness), "A 11, ليل", "where it was");
    harness.key(Key::Tab);
    harness.settle();
    assert_eq!(focused(&harness), "B 0, ليل", "the other cards are no stops");
    harness.key(Key::Enter);
    let lines = until_called(&client, &mut harness, "query");
    assert!(lines[0].starts_with(r#"query -- home "B" | play"#), "{lines:?}");
}

#[test]
fn a_click_moves_the_keyboard_to_another_card() {
    let (_, mut harness) = home(&page(&[songs("A", 5)]));
    harness.settle();
    let card = harness.get(Role::Button, "A 3, ليل").rect();
    harness.click_at((card.x + card.w / 2.0, card.bottom() - 6.0));
    harness.settle();
    assert_eq!(focused(&harness), "A 3, ليل");
    harness.key(Key::Left);
    harness.settle();
    assert_eq!(focused(&harness), "A 2, ليل");
}

/// The items of the menu that is open.
fn items(harness: &Harness<Gui>) -> Vec<String> {
    harness.all(Role::MenuItem).iter().filter_map(|item| item.name().map(str::to_owned)).collect()
}

fn menu_key(harness: &mut Harness<Gui>) {
    harness.shortcut(Shortcut::parse("shift-f10").unwrap());
    harness.settle();
}

#[test]
fn every_card_has_the_menu_of_what_it_is() {
    let album = json!({"name": "Red", "artist": "Ann", "file": "Red.mp3", "tracks": 3});
    let playlist = json!({"name": "Gym", "tracks": 3});
    for (section, card, title, wanted) in [
        (songs("A", 2), "A 0, ليل", "A 0", "Find similar songs"),
        (section("B", "albums", &json!([album])), "Red, Ann", "Red", "Go to artist"),
        (section("C", "playlists", &json!([playlist])), "Gym", "Gym", "Push to YouTube Music…"),
        (found(2, 9.0), "Found 0, New", "Found 0", "Open in YouTube Music"),
    ] {
        let (_, mut harness) = home(&page(&[section]));
        harness.settle();
        tab_to(&mut harness, card);
        harness.settle();
        menu_key(&mut harness);
        let by_key = items(&harness);
        assert!(by_key.iter().any(|item| item == wanted), "{card}: {by_key:?}");
        harness.key(Key::Escape);
        harness.settle();
        assert_eq!(focused(&harness), card, "the keyboard is back");

        let rect = harness.get(Role::Button, card).rect();
        harness.secondary_click_at((rect.x + rect.w / 2.0, rect.bottom() - 6.0));
        harness.settle();
        assert_eq!(items(&harness), by_key, "{card}: a right click");
        harness.key(Key::Escape);
        harness.settle();

        harness.move_to((rect.x + rect.w / 2.0, rect.y + 20.0));
        harness.settle();
        harness.click(Role::Button, &format!("More about {title}"));
        harness.settle();
        assert_eq!(items(&harness), by_key, "{card}: its button");
    }
}

#[test]
fn the_songs_of_a_card_play_next() {
    let album = json!({"name": "Red", "artist": "Ann", "file": "Red.mp3", "tracks": 3});
    let (client, mut harness) = home(&page(&[songs("A", 2), section("B", "albums", &json!([album]))]));
    harness.settle();
    for (card, songs) in [
        ("A 0, ليل", r"query -- library | where file~"),
        ("Red, Ann", r#"query -- album --artist "Ann" -- "Red""#),
    ] {
        tab_to(&mut harness, card);
        menu_key(&mut harness);
        harness.click(Role::MenuItem, "Play next");
        let line = until_called(&client, &mut harness, "query").remove(0);
        assert!(line.starts_with(songs) && line.ends_with("| play --background --next"), "{line}");
    }
}

#[test]
fn space_on_a_card_pauses_what_plays() {
    let (client, mut harness) = home(&page(&[songs("A", 2)]));
    report(&client, &mut harness, json!({"state": "playing", "player": "mpv", "file": "One.mp3"}));
    harness.settle();
    tab_to(&mut harness, "A 0, ليل");
    calls(&client);
    harness.key(Key::Space);
    harness.settle();
    assert_eq!(until_called(&client, &mut harness, "player"), ["player toggle"]);
    assert!(calls(&client).iter().all(|line| !line.starts_with("query")), "the card is not played");
}

#[test]
fn nothing_is_sent_before_it_is_allowed() {
    let mut asks = section("Recommended", "recommendations", &json!([]));
    asks["asks"] = json!(true);
    let (client, mut harness) = home(&page(&[asks]));
    harness.settle();
    assert!(shows(&harness, "are sent to YouTube Music"));
    std::thread::sleep(Duration::from_millis(100));
    harness.settle();
    assert!(calls(&client).is_empty());

    answer(&client, "home", page(&[section("Recommended", "recommendations", &json!([]))]));
    harness.click(Role::Button, "Allow recommended songs");
    let lines = until_called(&client, &mut harness, "recommend --refresh-cache");
    assert_eq!(lines, ["config set -- recommend.suggestions true", "recommend --refresh-cache"]);
}

#[test]
fn old_songs_are_replaced_once_a_day_and_nothing_else_is() {
    let (client, mut harness) = home(&page(&[found(3, 9.0), songs("New", 2)]));
    std::thread::sleep(Duration::from_millis(100));
    harness.settle();
    assert!(calls(&client).is_empty(), "they are of today");

    answer(&client, "home", page(&[found(3, 200_000.0), songs("New", 2)]));
    let more: Value = (3..6).map(suggestion).collect();
    // One `frame` may draw several times and take in what came between: the search ends when it is told to.
    hold(&client);
    harness.app.model.home.reload();
    until(&mut harness, "Found on");
    job(&mut harness, |job| job.can_cancel());
    assert_eq!(calls(&client), ["recommend --refresh-cache"]);

    // Like musicctl, which saves the songs before the job ends.
    let fresh = section("Recommended", "recommendations", &more);
    answer(&client, "home", page(&[fresh, songs("Changed", 2)]));
    *client.held.lock().unwrap() = Some("home".into());
    let number = *client.started.lock().unwrap();
    let envelope = json!({"ok": true, "data": {"recommendations": more}, "error": null, "meta": {}});
    client.say(json!({"type": "finished", "job": number, "envelope": envelope}));
    wait(&mut harness, |gui| gui.suggestions.songs().len() == 3);
    assert!(!shows(&harness, "Nothing new was found"), "they are only not read yet");
    *client.held.lock().unwrap() = None;
    until(&mut harness, "Found 5");
    assert!(harness.find(Role::Button, "New 0, ليل").is_some(), "the other rows stay");
    harness.settle();
    assert!(calls(&client).is_empty(), "once");
}

#[test]
fn a_recommended_song_is_heard_downloaded_or_dismissed() {
    let (client, mut harness) = home(&page(&[found(3, 9.0)]));
    harness.settle();
    let about = harness.get(Role::Button, "Found 1, New").node.description().unwrap_or_default().to_owned();
    assert_eq!(about, "Not downloaded. Enter: Preview.");
    tab_to(&mut harness, "Found 0, New");
    harness.key(Key::Right);
    harness.settle();
    harness.key(Key::Enter);
    let lines = until_called(&client, &mut harness, "play");
    assert!(
        lines[0].starts_with("play --background --start=2 --url https://youtu.be/00000000000"),
        "{lines:?}"
    );

    let card = harness.get(Role::Button, "Found 1, New").rect();
    harness.secondary_click_at((card.x + card.w / 2.0, card.bottom() - 6.0));
    harness.settle();
    let left: Value = [0, 2].into_iter().map(suggestion).collect();
    answer(&client, "recommend last", json!({"recommendations": left}));
    harness.click(Role::MenuItem, "Not interested");
    until_called(&client, &mut harness, "recommend dismiss");
    wait(&mut harness, |gui| gui.suggestions.songs().len() == 2);
    assert!(harness.find(Role::Button, "Found 1, New").is_none());
}

#[test]
fn without_music_it_says_how_to_begin() {
    let empty = json!({"greeting": "Good evening", "songs": 0, "plays": 0, "sections": []});
    let (_, mut harness) = home(&empty);
    wait(&mut harness, |gui| gui.model.setup.now.value.is_some());
    assert!(harness.find(Role::Heading, "Add your music").is_some());
    assert!(harness.find(Role::Button, "Add songs from a folder").is_some());
    harness.click(Role::Button, "Add a song by link");
    harness.settle();
    assert_eq!(harness.app.page, Page::Discover);
    assert!(harness.find(Role::Button, "Add").is_some());
    harness.app.page = Page::Home;
    harness.settle();
    harness.click(Role::Button, "Connect Spotify or YouTube Music");
    harness.settle();
    assert_eq!(harness.app.page, Page::Settings);
}

#[test]
fn the_last_list_goes_on_after_a_click_and_not_before() {
    let item = json!({"title": "Mix", "source": {"kind": "playlist", "name": "Mix"}, "label": "A - Two",
                      "file": "Two.mp3", "seconds": 80.0, "position": 2, "tracks": 20, "left": 12});
    let (client, mut harness) = home(&page(&[section("Continue", "continue", &json!([item]))]));
    harness.settle();
    assert!(shows(&harness, "12 of 20 songs left, at 1:20 · A - Two"));
    assert!(calls(&client).is_empty(), "nothing plays by itself");
    harness.click(Role::Button, "Continue");
    assert_eq!(until_called(&client, &mut harness, "play")[0], "play --resume --background");

    let source = json!({"kind": "playlist", "name": "Mix"});
    let now =
        json!({"state": "playing", "player": "mpv", "file": "One.mp3", "title": "One", "source": source});
    report(&client, &mut harness, now);
    // The other one is in the player bar.
    let pause = harness.all(Role::Button).into_iter().find(|it| it.name() == Some("Pause")).unwrap().center();
    harness.click_at(pause);
    until_called(&client, &mut harness, "player toggle");
    harness.click(Role::Button, "Open the list");
    harness.settle();
    assert_eq!(
        (harness.app.page, &harness.app.browse.source),
        (Page::Tracks, &Source::Playlist("Mix".into()))
    );
}

#[test]
fn what_stops_while_home_is_open_is_what_goes_on() {
    let item = json!({"title": "Before", "label": "A - Two", "file": "Two.mp3", "tracks": 20, "left": 12});
    let (client, mut harness) = home(&page(&[section("Continue", "continue", &json!([item]))]));
    let stop = |harness: &mut Harness<Gui>, title: &str| {
        answer(&client, "player last", json!({"player": null, "state": "stopped", "title": title}));
        client.say(json!({"type": "player", "player": null, "state": "stopped"}));
        wait(harness, |gui| {
            gui.player.now.player.is_none() && gui.player.now.title.as_deref() == Some(title)
        });
    };
    stop(&mut harness, "Two");
    assert!(shows(&harness, "12 of 20 songs left"), "as at each start: nothing played since");

    report(&client, &mut harness, json!({"state": "playing", "player": "mpv", "title": "Later"}));
    stop(&mut harness, "Later");
    assert!(harness.find(Role::Heading, "Continue").is_some());
    assert!(!shows(&harness, "12 of 20 songs left"), "that was the list before");
    calls(&client);
    harness.click(Role::Button, "Continue");
    assert_eq!(until_called(&client, &mut harness, "play")[0], "play --resume --background");
}

#[test]
fn it_is_read_again_when_it_is_opened_after_music_and_not_before() {
    let (client, mut harness) = home(&page(&[songs("Old", 2)]));
    answer(&client, "home", page(&[songs("Fresh", 2)]));
    report(&client, &mut harness, json!({"state": "playing", "player": "mpv", "file": "One.mp3"}));
    harness.settle();
    assert!(harness.find(Role::Button, "Old 0, ليل").is_some(), "nothing moves while it is looked at");
    harness.app.page = Page::Stats;
    harness.settle();
    harness.app.page = Page::Home;
    until(&mut harness, "Fresh 0");
}

#[test]
fn an_artist_on_a_card_leads_to_their_page() {
    let (_, mut harness) = home(&page(&[songs("A", 2)]));
    harness.settle();
    let link = harness.all(Role::Link).into_iter().find(|it| it.name() == Some("ليل")).unwrap().center();
    harness.click_at(link);
    harness.settle();
    assert_eq!((harness.app.page, &harness.app.browse.source), (Page::Tracks, &Source::Artist("ليل".into())));
}

#[test]
fn continue_is_the_only_button_that_stands_out() {
    let item = json!({"title": "Mix", "label": "A - Two", "file": "Two.mp3", "tracks": 20, "left": 12});
    let resume = section("Continue", "continue", &json!([item]));
    let days = section("days", "days", &json!([]));
    for (sections, stands_out) in [(vec![resume, days.clone()], false), (vec![days], true)] {
        let (client, mut harness) = home(&page(&sections));
        let old = json!([{"name": "Monday Recommendation", "made_on": "2026-12-07", "today": false}]);
        answer(&client, "recommend days", json!({"due": true, "mode": "ask", "size": 20, "days": old}));
        harness.app.daily.reload();
        until(&mut harness, "Make today's playlist");
        harness.settle();
        assert_eq!(filled(&harness, "Make today's playlist"), stands_out);
        assert!(stands_out || filled(&harness, "Continue"));
    }
}

#[test]
fn the_search_opens_from_home() {
    let (_, mut harness) = home(&page(&[songs("A", 2)]));
    harness.shortcut(Shortcut::parse("mod-f").unwrap());
    harness.settle();
    assert_eq!((harness.app.page, &harness.app.browse.source), (Page::Tracks, &Source::Library));
    assert_eq!(harness.focused().map(|it| it.node.role()), Some(Role::TextInput));
}
