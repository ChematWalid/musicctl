//! The search while typing, what it finds, and the filter beside it.

use super::features::{answer, until, until_called};
use super::*;

const KETTLE: &str = "search --limit=5 --group -- kettle";

fn song(title: &str, line: &str, marks: Value) -> Value {
    json!({"index": 1, "label": format!("A - {title}"), "artist": "A", "title": title,
           "file": format!("{title}.mp3"), "duration": 60, "line": line, "marks": marks})
}

fn groups() -> Value {
    let named =
        |name: &str| json!({"name": name, "artist": "", "year": null, "tracks": 3, "file": "One.mp3"});
    json!([
        {"kind": "songs", "total": 9, "items": [song("Kettle", "", json!([])), song("Black Kettle", "", json!([]))]},
        {"kind": "playlists", "total": 7, "items": [named("Kettle Mix")]},
        {"kind": "lyrics", "total": 1, "items": [song("Four", "Put the kettle on", json!([[8, 14]]))]},
    ])
}

/// Musicctl answers `line` with nothing found.
fn finds_nothing(client: &Fake, line: &str) {
    let nothing = json!({"ok": false, "data": null, "meta": {"warnings": ["No results."]},
        "error": {"type": "ExitCode", "message": "", "exit_code": 1}});
    client.answers.lock().unwrap().push((line.into(), nothing));
}

/// What was asked of the search.
fn asked(client: &Fake) -> Vec<String> {
    let searches = client.searches.lock().unwrap();
    searches.clone()
}

fn type_words(harness: &mut Harness<Gui>, words: &str) {
    harness.shortcut(cpui::Shortcut::command('f'));
    harness.settle();
    harness.type_text(words);
    pause(harness);
}

/// Long enough for the search to ask.
fn pause(harness: &mut Harness<Gui>) {
    harness.advance(Duration::from_millis(200));
    harness.frame();
}

/// The library, with the results for "kettle".
fn start_found() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    harness.click(Role::Link, "Library");
    wait(&mut harness, idle);
    answer(&client, KETTLE, groups());
    type_words(&mut harness, "kettle");
    until(&mut harness, "17 results for “kettle”");
    (client, harness)
}

#[test]
fn typing_asks_once_after_a_pause() {
    let (client, harness) = start_found();
    assert_eq!(asked(&client), [KETTLE]);
    assert!(shows(&harness, "In the lyrics") && shows(&harness, "Playlists"));
    assert!(harness.find(Role::Link, "Kettle Mix").is_some());
}

#[test]
fn one_letter_is_not_searched() {
    let (client, mut harness) = start();
    type_words(&mut harness, "k");
    harness.advance(Duration::from_secs(1));
    harness.settle();
    assert!(asked(&client).is_empty());
    assert_eq!(harness.all(Role::Row).len(), 3, "the list stays");
}

#[test]
fn old_results_stay_until_there_are_new_ones_and_late_ones_are_dropped() {
    let (client, mut harness) = start_found();
    *client.slow.lock().unwrap() = Some("search --limit=5 --group -- kettles".into());
    answer(
        &client,
        "search --limit=5 --group -- kettles",
        json!([{"kind": "songs", "total": 1, "items": [song("Late", "", json!([]))]}]),
    );
    let blues = json!([{"kind": "songs", "total": 1, "items": [song("Blues", "", json!([]))]}]);
    client.answers.lock().unwrap().insert(
        0,
        (
            "search --limit=5 --group -- kettles blues".into(),
            json!({"ok": true, "data": blues, "error": null, "meta": {}}),
        ),
    );
    harness.type_text("s");
    pause(&mut harness);
    assert!(shows(&harness, "17 results for “kettle”"), "no empty page meanwhile");
    harness.type_text(" blues");
    pause(&mut harness);
    until(&mut harness, "1 result for “kettles blues”");
    std::thread::sleep(Duration::from_millis(400)); // the slow answer comes
    harness.settle();
    assert!(shows(&harness, "1 result for “kettles blues”"));
}

#[test]
fn enter_plays_the_best_result_and_down_goes_into_the_list() {
    let (client, mut harness) = start_found();
    calls(&client);
    harness.key(cpui::Key::Enter);
    let played = until_called(&client, &mut harness, "query -- search");
    assert_eq!(
        played.last().unwrap(),
        "query -- search --limit 500 -- \"kettle\" | play --background --start 1 --song \"Kettle.mp3\""
    );
    harness.key(cpui::Key::Down);
    harness.settle();
    assert_ne!(harness.focused().expect("the list has it").node.role(), Role::TextInput);
}

#[test]
fn enter_before_the_answer_plays_once_it_is_there() {
    let (client, mut harness) = start();
    harness.click(Role::Link, "Library");
    wait(&mut harness, idle);
    answer(&client, KETTLE, groups());
    harness.shortcut(cpui::Shortcut::command('f'));
    harness.settle();
    harness.type_text("kettle");
    harness.key(cpui::Key::Enter);
    let played = until_called(&client, &mut harness, "query -- search");
    assert!(played.last().unwrap().contains("Kettle.mp3"), "{played:?}");
}

#[test]
fn escape_clears_the_words_and_then_leaves() {
    let (_, mut harness) = start_found();
    harness.key(cpui::Key::Escape);
    harness.settle();
    assert_eq!(harness.app.search.typed, "");
    assert_eq!(harness.focused().unwrap().node.role(), Role::TextInput);
    assert_eq!(harness.all(Role::Row).len(), 3, "the library is there again");
    harness.key(cpui::Key::Escape);
    harness.settle();
    assert_ne!(harness.focused().expect("the songs have it").node.role(), Role::TextInput);
    harness.key(cpui::Key::Down);
    assert_eq!(harness.app.browse.selection.len(), 1);
}

#[test]
fn all_songs_open_as_a_list_and_all_of_another_kind_in_place() {
    let (client, mut harness) = start_found();
    answer(&client, "search --limit=500 --group -- kettle", groups());
    harness.click(Role::Button, "Show all 7: Playlists");
    harness.settle();
    until(&mut harness, "All results");
    assert!(!shows(&harness, "In the lyrics"));
    harness.click(Role::Button, "All results");
    until(&mut harness, "In the lyrics");
    answer(&client, "search --limit=500 -- kettle", json!([song("Kettle", "", json!([]))]));
    harness.click(Role::Button, "Show all 9: Songs");
    wait(&mut harness, |gui| idle(gui) && gui.browse.source == Source::Search("kettle".into()));
    until(&mut harness, "Results for “kettle”");
}

#[test]
fn a_correction_is_said_and_can_be_taken() {
    let (client, mut harness) = start();
    harness.click(Role::Link, "Library");
    wait(&mut harness, idle);
    let corrected = json!({"ok": true, "data": groups(), "error": null, "meta": {"corrected": "kettle"}});
    client.answers.lock().unwrap().push(("search --limit=5 --group -- ketle".into(), corrected));
    answer(&client, KETTLE, groups());
    type_words(&mut harness, "ketle");
    until(&mut harness, "No results for “ketle”. Showing 17 results for “kettle”.");
    harness.click(Role::Button, "Search for kettle");
    until(&mut harness, "17 results for “kettle”");
    assert_eq!(harness.app.search.typed, "kettle");
}

#[test]
fn an_open_playlist_is_searched_first() {
    let (client, mut harness) = start();
    finds_nothing(&client, "search --limit=5 --group --in=Mix -- kettle");
    answer(&client, KETTLE, groups());
    type_words(&mut harness, "kettle");
    until(&mut harness, "No results for “kettle” in Mix");
    harness.click(Role::Button, "Search everywhere");
    until(&mut harness, "17 results for “kettle”");
    assert!(harness.app.browse.source == Source::Playlist("Mix".into()));
    harness.click(Role::RadioButton, "In Mix");
    until(&mut harness, "No results for “kettle” in Mix");
}

#[test]
fn from_another_page_the_whole_library_is_searched() {
    let (client, mut harness) = start();
    harness.app.page = Page::Settings;
    harness.settle();
    answer(&client, KETTLE, groups());
    type_words(&mut harness, "kettle");
    until(&mut harness, "17 results for “kettle”");
}

#[test]
fn nothing_found_leads_to_youtube_music_with_the_words() {
    let (client, mut harness) = start();
    harness.click(Role::Link, "Library");
    wait(&mut harness, idle);
    finds_nothing(&client, "search");
    type_words(&mut harness, "xqzt");
    until(&mut harness, "No results for “xqzt”");
    assert!(harness.find(Role::Button, "Clear the filter").is_none());
    harness.click(Role::Button, "Search on YouTube Music");
    harness.settle();
    assert_eq!(harness.app.page, Page::Discover);
    assert_eq!(harness.get(Role::TextInput, "Song").node.value(), Some("xqzt"));
}

#[test]
fn a_filter_that_hides_all_results_can_be_cleared() {
    let (client, mut harness) = start();
    harness.click(Role::Link, "Library");
    wait(&mut harness, idle);
    filter_by(&mut harness, "jazz");
    wait(&mut harness, |gui| idle(gui) && gui.browse.applied_filter == "jazz");
    harness.key(cpui::Key::Escape);
    finds_nothing(&client, "search --limit=5 --group --where=jazz -- kettle");
    answer(&client, KETTLE, groups());
    type_words(&mut harness, "kettle");
    until(&mut harness, "No results for “kettle”");
    harness.click(Role::Button, "Clear the filter");
    until(&mut harness, "17 results for “kettle”");
}

#[test]
fn choices_in_the_filter_menu_are_used_at_once() {
    let (client, mut harness) = start();
    harness.click(Role::Button, "Filter");
    harness.settle();
    harness.click(Role::CheckBox, "In no playlist");
    wait(&mut harness, |gui| idle(gui) && gui.browse.applied_filter == "playlist=\"\"");
    assert!(harness.find(Role::Button, "Filter · 1").is_some());
    until(&mut harness, "Showing 3 of 3 songs · in no playlist");
    harness.click(Role::Button, "Clear all");
    wait(&mut harness, |gui| idle(gui) && gui.browse.applied_filter.is_empty());
    drop(client);
}

#[test]
fn the_window_says_how_far_the_library_is_read() {
    let (client, mut harness) = start();
    harness.click(Role::Link, "Library");
    wait(&mut harness, idle);
    *client.slow.lock().unwrap() = Some("search".into());
    answer(&client, KETTLE, groups());
    type_words(&mut harness, "kettle");
    for _ in 0..30 {
        client.say(json!({"type": "reading", "done": 340, "total": 6000}));
        harness.advance(Duration::from_millis(20));
        harness.frame();
        std::thread::sleep(Duration::from_millis(5));
        if shows(&harness, "340 of 6000") {
            break;
        }
    }
    assert!(shows(&harness, "Reading your library…") && shows(&harness, "340 of 6000"));
    until(&mut harness, "17 results for “kettle”");
}

#[test]
fn a_change_in_the_library_searches_again_and_keeps_what_is_open() {
    let (client, mut harness) = start_found();
    answer(&client, "search --limit=500 --group -- kettle", groups());
    harness.click(Role::Button, "Show all 7: Playlists");
    until(&mut harness, "All results");
    let before = asked(&client).len();
    client.say(json!({"type": "library", "playlists": null}));
    wait(&mut harness, |gui| idle(gui) && asked(&client).len() > before && !gui.search.found.loading);
    assert_eq!(asked(&client).last().unwrap(), "search --limit=500 --group -- kettle");
    assert!(shows(&harness, "All results"));
}

/// Many results, in a window that has no room for them all.
fn start_tall() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    harness.click(Role::Link, "Library");
    wait(&mut harness, idle);
    let songs: Vec<_> = (1..=5).map(|i| song(&format!("Kettle {i}"), "", json!([]))).collect();
    let artist = json!({"name": "Amber", "artist": "", "year": null, "tracks": 3, "file": "One.mp3"});
    let album = json!({"name": "Tea", "artist": "Amber", "year": 2012, "tracks": 3, "file": "One.mp3"});
    let all = json!([{"kind": "songs", "total": 9, "items": songs},
        {"kind": "artists", "total": 1, "items": [artist]}, {"kind": "albums", "total": 1, "items": [album]},
        {"kind": "lyrics", "total": 5, "items": songs}]);
    answer(&client, KETTLE, all);
    type_words(&mut harness, "kettle");
    until(&mut harness, "16 results for “kettle”");
    harness.settle();
    (client, harness)
}

#[test]
fn the_wheel_over_a_song_scrolls_the_results() {
    let (_, mut harness) = start_tall();
    let before = harness.get(Role::Heading, "Songs").rect();
    let row = harness.all(Role::Row)[1].center();
    harness.scroll_at(row, 0.0, 100.0);
    harness.settle();
    assert_ne!(harness.get(Role::Heading, "Songs").rect(), before);
}

/// The rows that are selected.
fn selected(harness: &Harness<Gui>) -> Vec<usize> {
    let rows = harness.all(Role::Row).into_iter().enumerate();
    rows.filter(|(_, row)| row.node.is_selected() == Some(true)).map(|(i, _)| i).collect()
}

#[test]
fn the_keyboard_is_on_one_row_and_each_result_is_one_stop() {
    let (_, mut harness) = start_tall();
    for row in [0, 1] {
        harness.key(cpui::Key::Down);
        harness.settle();
        assert_eq!(selected(&harness), [row]);
    }
    for stop in ["Amber", "Tea"] {
        harness.key(cpui::Key::Tab);
        harness.settle();
        assert_eq!(harness.focused().unwrap().name(), Some(stop));
        assert!(selected(&harness).is_empty());
    }
}

#[test]
fn results_open_their_pages_and_back_leads_to_the_results() {
    let (client, mut harness) = start_tall();
    harness.resize(1200, 1400);
    harness.settle();
    let page = json!({"name": "Amber", "songs": []});
    for line in ["artist -- A", "album --artist=Amber -- Tea"] {
        answer(&client, line, page.clone());
    }
    let album = Source::Album { artist: "Amber".into(), album: "Tea".into() };
    let artist = |name: &str| Source::Artist(name.into());
    // The artist, the album, the artist below its name, and that of a song.
    for (name, nth, source) in [
        ("Amber", 0, artist("Amber")),
        ("Tea", 0, album),
        ("Amber", 1, artist("Amber")),
        ("A", 0, artist("A")),
    ] {
        let links = harness.all(Role::Link);
        let link = links.iter().filter(|it| it.name() == Some(name)).nth(nth).expect(name).center();
        harness.click_at(link);
        wait(&mut harness, |gui| idle(gui) && gui.browse.source == source);
        assert_eq!(harness.app.search.typed, "", "{name}");
        harness.click(Role::Button, "Back");
        wait(&mut harness, idle);
        pause(&mut harness);
        until(&mut harness, "16 results for “kettle”");
        harness.settle();
        assert_eq!(harness.app.search.typed, "kettle");
        assert_eq!(harness.app.browse.source, Source::Library);
    }
}

#[test]
fn songs_that_were_found_have_hearts() {
    let (client, mut harness) = start_tall();
    harness.key(cpui::Key::Down);
    harness.settle();
    calls(&client);
    harness.click(Role::Button, "Like");
    until_called(&client, &mut harness, "like -- Kettle 1.mp3");
}

#[test]
fn an_answer_for_a_list_that_was_left_is_dropped() {
    let (client, mut harness) = start();
    harness.click(Role::Link, "Library");
    wait(&mut harness, idle);
    *client.slow.lock().unwrap() = Some(KETTLE.into());
    answer(&client, KETTLE, groups());
    type_words(&mut harness, "kettle");
    harness.click(Role::Link, "Mix");
    finds_nothing(&client, "search --limit=5 --group --in=Mix -- teapot");
    type_words(&mut harness, "teapot");
    until(&mut harness, "No results for “teapot” in Mix");
    std::thread::sleep(Duration::from_millis(400)); // the slow answer comes
    harness.settle();
    assert!(shows(&harness, "No results for “teapot” in Mix"));
}
