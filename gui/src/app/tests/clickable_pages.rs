//! What covers and names lead to on each page: with the pointer, the keyboard and a right click.

use cpui::Key;

use super::clickable::{asked, now_playing, tab_to};
use super::features::{answer, recent, start_smart, until};
use super::player::queue;
use super::*;

/// The songs of the library, which are found by their names.
fn library(client: &Fake) {
    let song = |title: &str| {
        json!({"label": format!("A - {title}"), "artist": "A", "artists": ["A"],
                                    "title": title, "file": format!("{title}.mp3"), "duration": 60})
    };
    answer(client, "query -- library", json!({"tracks": [song("One"), song("Two")]}));
}

fn has(harness: &Harness<Gui>, role: Role, name: &str) -> bool {
    harness.find(role, name).is_some()
}

/// Opens the menu of a button and closes it. Returns whether it has `item`.
fn menu_has(harness: &mut Harness<Gui>, button: &str, item: &str) -> bool {
    harness.secondary_click(Role::Button, button);
    harness.settle();
    let found = has(harness, Role::MenuItem, item);
    harness.key(Key::Escape);
    harness.settle();
    found
}

/// Whether a command plays the song with this file.
fn plays(client: &Fake, harness: &mut Harness<Gui>, file: &str) {
    let line = asked(client, harness, "query");
    let file = file.replace('.', "\\x2e");
    assert!(line.contains(&file) && line.contains("| play"), "{line}");
}

fn opened(harness: &mut Harness<Gui>, source: &Source) {
    wait(harness, |gui| gui.page == Page::Tracks && gui.browse.source == *source);
}

fn mix() -> Source {
    Source::Playlist("Mix".into())
}

/// Now playing, with a song of this album.
fn on_stage(album: Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = now_playing(queue(&["One", "Two", "Three"], 1));
    let more = json!({"album": album, "album_artist": "A", "artist": "A", "source": {"kind": "playlist", "name": "Mix"}});
    super::player::report(&client, &mut harness, more);
    harness.app.browse.source = Source::Library;
    harness.settle();
    (client, harness)
}

#[test]
fn the_large_cover_and_the_title_open_the_album_or_else_the_list() {
    let album = Source::Album { album: "Red".into(), artist: "A".into() };
    let (_, mut harness) = on_stage("Red".into());
    harness.click(Role::Button, "Open Red");
    opened(&mut harness, &album);

    let (_, mut harness) = on_stage("Red".into());
    tab_to(&mut harness, "Open Red");
    harness.key(Key::Enter);
    opened(&mut harness, &album);

    let (_, mut harness) = on_stage(Value::Null);
    harness.click(Role::Button, "Open Mix");
    opened(&mut harness, &mix());

    for (page, wanted) in [(json!("Red"), album), (Value::Null, mix())] {
        let (_, mut harness) = on_stage(page);
        // The title of the song, the largest of those with this name.
        let titles = harness.all(Role::Label).into_iter().filter(|it| it.name() == Some("Two"));
        let title = titles.max_by(|a, b| a.rect().h.total_cmp(&b.rect().h)).unwrap().center();
        harness.click_at(title);
        opened(&mut harness, &wanted);
    }
}

#[test]
fn now_playing_names_the_list_and_has_one_menu() {
    let (_, mut harness) = on_stage("Red".into());
    let links = harness.all(Role::Link).into_iter().filter(|it| it.name() == Some("Mix"));
    let link = links.max_by(|a, b| a.center().0.total_cmp(&b.center().0)).unwrap().center();
    assert!(menu_has(&mut harness, "Open Red", "Stop"));
    harness.click_at(link);
    opened(&mut harness, &mix());
}

#[test]
fn artists_in_up_next_are_links_if_the_library_has_the_song() {
    let mut list = queue(&["One", "Two", "Three", "Stream"], 1);
    for (row, artist) in [(2, "Near"), (3, "Far")] {
        list[row]["artist"] = artist.into();
        list[row]["artists"] = json!([artist]);
    }
    (list[3]["file"], list[3]["artists"]) = (Value::Null, json!([]));
    let (client, mut harness) = now_playing(list);
    harness.click(Role::RadioButton, "Up next");
    harness.settle();
    assert!(!has(&harness, Role::Link, "Far"));
    let link = harness.all(Role::Link).into_iter().rfind(|it| it.name() == Some("Near")).unwrap().center();
    harness.click_at(link);
    opened(&mut harness, &Source::Artist("Near".into()));
    assert!(calls(&client).iter().all(|line| !line.starts_with("player queue jump")));
}

/// Home with a list to go on with.
fn resuming(source: Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    let item = json!({"title": "The list", "source": source, "label": "A - Two", "file": "Two.mp3",
                      "seconds": 80.0, "position": 2, "tracks": 20, "left": 12});
    let section = json!({"id": "Continue", "title": "Continue", "kind": "continue", "items": [item],
                         "reason": "", "made": null, "asks": false});
    answer(
        &client,
        "home",
        json!({"greeting": "Good evening", "songs": 40, "plays": 9, "sections": [section]}),
    );
    harness.app.browse.source = Source::Library;
    harness.app.model.home.reload();
    harness.app.page = Page::Home;
    until(&mut harness, "12 of 20 songs left");
    harness.settle();
    calls(&client);
    (client, harness)
}

#[test]
fn continue_opens_its_list() {
    let list = || json!({"kind": "playlist", "name": "Mix"});
    let (client, mut harness) = resuming(list());
    harness.click(Role::Button, "Open the list of The list");
    opened(&mut harness, &mix());
    assert!(calls(&client).iter().all(|line| !line.starts_with("play")), "it does not play");

    let (_, mut harness) = resuming(list());
    harness.click(Role::Link, "The list");
    opened(&mut harness, &mix());

    let (_, mut harness) = resuming(list());
    assert!(menu_has(&mut harness, "Open the list of The list", "Shuffle the order"));
    tab_to(&mut harness, "Open the list");
    harness.key(Key::Enter);
    opened(&mut harness, &mix());

    let (_, harness) = resuming(Value::Null);
    assert!(!has(&harness, Role::Link, "The list"));
    assert!(!has(&harness, Role::Button, "Open the list of The list"));
}

#[test]
fn a_smart_playlist_opens_by_its_cover_and_name() {
    for role in [Role::Button, Role::Link] {
        let (client, mut harness) = start_smart();
        answer(&client, "list", json!([{"name": "Built", "tracks": 4}]));
        client.say(json!({"type": "library", "playlists": null}));
        wait(&mut harness, |gui| gui.shared.known_playlists().iter().any(|list| list.name == "Built"));
        let name = if role == Role::Button { "Show Built" } else { "Built" };
        assert!(!has(&harness, role, &name.replace("Built", "New")), "it was not built");
        // The sidebar has it too.
        let named = harness.all(role).into_iter().filter(|it| it.name() == Some(name));
        let place = named.max_by(|a, b| a.center().0.total_cmp(&b.center().0)).unwrap().center();
        harness.click_at(place);
        opened(&mut harness, &Source::Playlist("Built".into()));
    }
}

#[test]
fn songs_that_a_rule_finds_play() {
    let (client, mut harness) = start_smart();
    library(&client);
    harness.click(Role::Button, "New smart playlist");
    harness.settle();
    harness.click(Role::MenuItem, "From scratch");
    until(&mut harness, "One");
    wait(&mut harness, |gui| !gui.shared.covers.is_asking());
    wait(&mut harness, |_| true);
    calls(&client);
    assert!(!has(&harness, Role::Button, "Play Two"), "B - Two is not in the library");
    assert!(menu_has(&mut harness, "Play One", "Play next"));
    harness.click(Role::Button, "Play One");
    plays(&client, &mut harness, "One.mp3");
    tab_to(&mut harness, "Play One");
    harness.key(Key::Enter);
    plays(&client, &mut harness, "One.mp3");
    harness.click(Role::Link, "A");
    opened(&mut harness, &Source::Artist("A".into()));
}

#[test]
fn an_earlier_day_opens_its_playlist() {
    for role in [Role::Button, Role::Link] {
        let (client, mut harness) = start();
        let day = json!({"name": "Mix", "weekday": "Monday", "made_on": "2026-12-07", "seeds": [],
                         "reason": "Because", "tracks": 20, "today": false});
        answer(
            &client,
            "recommend days",
            json!({"due": false, "mode": "ask", "size": 20, "days": [day], "last_run": null}),
        );
        harness.app.browse.source = Source::Library;
        harness.app.daily.reload();
        harness.click(Role::Link, "Discover");
        harness.settle();
        harness.click(Role::Tab, "Each day");
        until(&mut harness, "Because");
        harness.settle();
        let named = |it: &str| it.contains("7 December") || it.contains("December 7");
        let covers = harness.all(role).into_iter().filter(|it| it.name().is_some_and(named));
        let place = covers.min_by(|a, b| a.center().0.total_cmp(&b.center().0)).expect("the day").center();
        harness.click_at(place);
        opened(&mut harness, &mix());
    }
}

/// Discover with a song by an artist of the library, and one by another.
fn discover() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    library(&client);
    let song = |artist: &str, title: &str, seed: &str| {
        json!({"artist": artist, "title": title, "url": format!("https://youtu.be/{title}"), "video_id": title,
               "seed": seed, "duration": 185, "file": null, "cover": null})
    };
    let songs = [song("A", "First", "A - One"), song("New", "Second", "Gone - Away")];
    answer(&client, "recommend last", json!({"recommendations": songs}));
    harness.click(Role::Link, "Discover");
    until(&mut harness, "First");
    wait(&mut harness, |gui| !gui.shared.covers.is_asking());
    wait(&mut harness, |_| true);
    calls(&client);
    (client, harness)
}

#[test]
fn what_a_recommendation_comes_from_plays_and_known_artists_are_links() {
    let (client, mut harness) = discover();
    assert!(!has(&harness, Role::Link, "New"), "the library has nothing of that artist");
    assert!(!has(&harness, Role::Button, "Play Gone - Away"));
    assert!(menu_has(&mut harness, "Play A - One", "Play next"));
    harness.click(Role::Button, "Play A - One");
    plays(&client, &mut harness, "One.mp3");
    tab_to(&mut harness, "Play A - One");
    harness.key(Key::Enter);
    plays(&client, &mut harness, "One.mp3");
    harness.click(Role::Link, "A");
    opened(&mut harness, &Source::Artist("A".into()));
}

#[test]
fn the_cover_of_a_recommendation_lets_hear_it() {
    let (client, mut harness) = discover();
    harness.click(Role::Button, "Play New - Second");
    let line = asked(&client, &mut harness, "play --background");
    assert!(line.contains("Second"), "{line}");
}

/// Activity, of a playlist and a song that are there and of two that are gone.
fn activity() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    library(&client);
    let run = |id, minutes, command, title| recent(id, minutes, command, title, Value::Null);
    let runs = json!([
        run("1", 0.1, "playlist drop -- Mix 1", "Removed from Mix"),
        run("2", 0.2, "add --playlist=Mix -- 'A - One'", "Added one"),
        run("3", 0.3, "playlist drop -- Gone 1", "Removed from Gone"),
        run("4", 0.4, "add --playlist=Mix -- 'Gone - Away'", "Added another"),
    ]);
    answer(&client, "activity", runs);
    harness.app.shared.activity.reload();
    harness.app.browse.source = Source::Library;
    open_tool(&mut harness, "Activity");
    until(&mut harness, "Added another");
    wait(&mut harness, |gui| !gui.shared.covers.is_asking());
    wait(&mut harness, |_| true);
    calls(&client);
    (client, harness)
}

#[test]
fn the_cover_in_the_activity_opens_or_plays_what_is_still_there() {
    let (client, mut harness) = activity();
    assert!(!has(&harness, Role::Button, "Open Gone"));
    assert!(!has(&harness, Role::Button, "Play Gone - Away"));
    harness.click(Role::Button, "Play A - One");
    plays(&client, &mut harness, "One.mp3");
    tab_to(&mut harness, "Open Mix");
    harness.key(Key::Enter);
    opened(&mut harness, &mix());

    let (_, mut harness) = activity();
    assert!(menu_has(&mut harness, "Open Mix", "Copy command"));
    harness.click(Role::Button, "Open Mix");
    opened(&mut harness, &mix());
}

/// The statistics, where the song played most has this file.
fn statistics(file: Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    let top = json!({"track": "A - One", "plays": 5, "file": file});
    answer(&client, "stats", json!({"total_plays": 9, "top_tracks": [top]}));
    harness.app.page = Page::Stats;
    until(&mut harness, "is what you play most");
    harness.settle();
    calls(&client);
    (client, harness)
}

#[test]
fn the_large_cover_of_the_statistics_plays_the_song() {
    let name = "Play what you play most";
    let (client, mut harness) = statistics("One.mp3".into());
    assert!(menu_has(&mut harness, name, "Play next"));
    harness.click(Role::Button, name);
    plays(&client, &mut harness, "One.mp3");
    tab_to(&mut harness, name);
    harness.key(Key::Enter);
    plays(&client, &mut harness, "One.mp3");

    let (_, harness) = statistics(Value::Null);
    assert!(!has(&harness, Role::Button, name));
}

#[test]
fn the_cover_in_the_details_plays_the_song() {
    let (client, mut harness) = start();
    answer(&client, "show", json!({"title": "The one", "artist": "A", "artists": ["A"], "file": "One.mp3"}));
    harness.click(Role::Button, "Show details");
    let row = harness.all(Role::Row)[0].center();
    harness.click_at(row);
    wait(&mut harness, |gui| gui.browse.details.value.is_some());
    calls(&client);
    assert!(menu_has(&mut harness, "Play The one", "Play next"));
    harness.click(Role::Button, "Play The one");
    plays(&client, &mut harness, "One.mp3");
    tab_to(&mut harness, "Play The one");
    harness.key(Key::Enter);
    plays(&client, &mut harness, "One.mp3");
}
