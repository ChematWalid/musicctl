//! The pages of artists and albums, the links to them, and the way back.

use cpui::{Key, Shortcut};

use super::features::{answer, until, until_called};
use super::*;

fn song(title: &str) -> Value {
    json!({"index": 1, "label": format!("Juno, Milo - {title}"), "artist": "Juno, Milo",
           "artists": ["Juno", "Milo"], "title": title, "file": format!("{title}.mp3"), "duration": 60,
           "album": "Harbour \"live\"", "album_artist": "Juno", "plays": 4})
}

fn album() -> Value {
    json!({"name": "Harbour \"live\"", "artist": "Juno", "year": 1995, "tracks": 2, "plays": 7,
           "file": "First.mp3"})
}

/// "Mix" has 40 songs by Juno and Milo, and both have pages.
fn start_linked() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    let songs: Vec<_> = (1..=40).map(|i| song(&format!("S{i}"))).collect();
    answer(&client, "list --where", json!(songs));
    answer(&client, "list -- Mix", json!(songs));
    let page = json!({"name": "Juno", "plays": 7, "albums": [album()], "most_played": [song("First")],
                      "playlists": ["Mix"], "songs": [song("First"), song("Second")]});
    answer(&client, "artist -- Juno", page);
    let page = json!({"name": "Harbour \"live\"", "artist": "Juno", "year": 1995, "playlists": [],
                      "songs": [song("First"), song("Second")]});
    answer(&client, "album --artist=Juno", page);
    harness.app.shared.stale = true;
    wait(&mut harness, |gui| idle(gui) && gui.browse.shown().len() == 40);
    calls(&client);
    (client, harness)
}

fn source(harness: &Harness<Gui>) -> Source {
    harness.app.browse.source.clone()
}

fn juno() -> Source {
    Source::Artist("Juno".into())
}

fn harbour() -> Source {
    Source::Album { artist: "Juno".into(), album: "Harbour \"live\"".into() }
}

/// Uses the first of the links called `name`.
fn follow(harness: &mut Harness<Gui>, name: &str) {
    let links = harness.all(Role::Link);
    let link = links.iter().find(|link| link.name() == Some(name)).expect(name);
    harness.click_at(link.center());
    wait(harness, idle);
}

#[test]
fn names_lead_to_their_pages_and_back_restores_the_place() {
    let (_, mut harness) = start_linked();
    let rows = harness.all(Role::Row);
    harness.click_at(rows[2].center());
    harness.scroll_at(rows[2].center(), 0.0, 700.0);
    harness.settle();
    let (place, chosen) = (harness.app.shared.scrolled, harness.app.browse.selection.clone());
    assert_ne!(place, crate::state::trail::Scrolled::default());
    follow(&mut harness, "Juno");
    assert_eq!(source(&harness), juno());
    assert!(shows(&harness, "Played most") && shows(&harness, "1995 · 2 songs"));
    follow(&mut harness, "Harbour \"live\"");
    assert_eq!(source(&harness), harbour());
    harness.shortcut(Shortcut::parse("alt-left").unwrap());
    wait(&mut harness, idle);
    assert_eq!(source(&harness), juno());
    harness.click(Role::Button, "Back");
    wait(&mut harness, idle);
    assert_eq!(source(&harness), Source::Playlist("Mix".into()));
    assert_eq!(harness.app.browse.selection, chosen);
    assert_eq!(harness.app.shared.scrolled, place);
}

#[test]
fn back_leads_through_all_pages_and_past_a_deleted_playlist() {
    let (client, mut harness) = start_linked();
    for name in ["Discover", "Mix", "Statistics", "Library"] {
        harness.click(Role::Link, name);
    }
    wait(&mut harness, idle);
    answer(&client, "list", json!([]));
    client.answers.lock().unwrap().rotate_left(1); // songs have answers of their own
    harness.app.shared.stale = true;
    wait(&mut harness, |gui| idle(gui) && gui.shared.known_playlists().is_empty());
    harness.ctx.input.back = true; // the button of the mouse
    harness.frame();
    assert_eq!(harness.app.page, Page::Stats);
    harness.settle();
    harness.shortcut(Shortcut::parse("alt-left").unwrap());
    assert_eq!(harness.app.page, Page::Discover, "the playlist between them is gone");
}

#[test]
fn links_and_covers_work_with_the_keyboard() {
    let (client, mut harness) = start_linked();
    follow(&mut harness, "Juno");
    let on = |harness: &mut Harness<Gui>, role: Role, name: &str| {
        for _ in 0..200 {
            harness.key(Key::Tab);
            if harness.focused().is_some_and(|it| it.node.role() == role && it.name() == Some(name)) {
                harness.key(Key::Enter);
                return;
            }
        }
        panic!("the keyboard never reached {name}");
    };
    on(&mut harness, Role::Button, "Play Harbour \"live\"");
    let played = r#"query -- album --artist "Juno" -- "Harbour \"live\"" | play --background"#;
    assert!(until_called(&client, &mut harness, "query").contains(&played.to_owned()));
    on(&mut harness, Role::Link, "Harbour \"live\"");
    wait(&mut harness, idle);
    assert_eq!(source(&harness), harbour());
}

#[test]
fn the_song_that_plays_leads_to_its_artists() {
    let (client, mut harness) = start_linked();
    let mut now = json!({"type": "player", "player": "mpv", "state": "playing", "title": "First", "artist": "Juno, Milo",
                         "artists": ["Juno", "Milo"], "album": "Harbour \"live\"", "album_artist": "Juno",
                         "file": "First.mp3"});
    harness.click(Role::Button, "Now playing");
    client.say(now.clone());
    // The lyrics move the names.
    wait(&mut harness, |gui| gui.player.now.has_song() && !gui.words.is_new() && !gui.words.loading);
    follow(&mut harness, "Harbour \"live\"");
    assert_eq!((harness.app.page, source(&harness)), (Page::Tracks, harbour()));
    harness.click(Role::Link, "Statistics");
    follow(&mut harness, "Juno"); // in the bar below
    assert_eq!((harness.app.page, source(&harness)), (Page::Tracks, juno()));
    harness.click(Role::Link, "Statistics");
    now["file"] = Value::Null;
    now["title"] = json!("Elsewhere");
    client.say(now);
    until(&mut harness, "Elsewhere");
    assert!(harness.find(Role::Link, "Juno").is_none(), "the library may not have them");
}

#[test]
fn the_library_shows_its_artists_and_albums() {
    let (client, mut harness) = start_linked();
    answer(
        &client,
        "artists",
        json!([{"name": "Juno", "albums": 1, "tracks": 2, "plays": 7, "file": "First.mp3"}]),
    );
    answer(&client, "albums", json!([album()]));
    harness.click(Role::Link, "Library");
    wait(&mut harness, idle);
    harness.click(Role::RadioButton, "Albums");
    until(&mut harness, "1995");
    harness.click(Role::Button, "Play Harbour \"live\"");
    until_called(&client, &mut harness, "query -- album");
    harness.click(Role::RadioButton, "Artists");
    until(&mut harness, "1 album");
    follow(&mut harness, "Juno");
    assert_eq!(source(&harness), juno());
    harness.click(Role::Button, "Back");
    assert_eq!(harness.app.page, Page::Artists);
    harness.click(Role::Link, "Library");
    wait(&mut harness, idle);
    assert_eq!((harness.app.page, source(&harness)), (Page::Tracks, Source::Library));
}

#[test]
fn nothing_in_the_statistics_is_a_dead_end() {
    let (client, mut harness) = start_linked();
    let top = json!({"unique_tracks": 2, "total_plays": 9, "playlists": [],
        "top_tracks": [{"track": "Juno - First", "plays": 5, "file": "First.mp3"},
                       {"track": "Gone - Away", "plays": 1, "file": null}],
        "top_artists": [{"artist": "Juno", "plays": 7}]});
    let sections = json!({"trends": [{"month": "2026-01", "plays": 3, "top_artist": "Juno"}],
        "forgotten": [{"label": "Juno - Second", "file": "Second.mp3", "plays": 4, "last_played": "2025-01-01"}],
        "genres": [{"genre": "Hip Hop", "tracks": 2, "plays": 3}, {"genre": "", "tracks": 1, "plays": 0}],
        "decades": [{"decade": "1990s", "tracks": 2, "plays": 3}]});
    let play =
        json!({"played_at": "2026-12-01T10:00:00", "artist": "Juno", "title": "First", "file": "First.mp3"});
    answer(&client, "stats", top);
    answer(&client, "stats all", sections);
    answer(&client, "history", json!({"plays": [play]}));
    let tab = |harness: &mut Harness<Gui>, name: &str, sign: &str| {
        harness.click(Role::Link, "Statistics");
        harness.click(Role::Tab, name);
        until(harness, sign);
        wait(harness, |_| true);
    };
    for (name, sign) in [
        ("Most played", "is what you play most"),
        ("Habits", "January 2026"),
        ("Recently played", "2026-12-01 10:00"),
    ] {
        tab(&mut harness, name, sign);
        follow(&mut harness, "Juno");
        assert_eq!(source(&harness), juno(), "{name}");
    }
    tab(&mut harness, "Most played", "is what you play most");
    assert!(harness.find(Role::Button, "Play Away").is_none());
    calls(&client);
    harness.click(Role::Button, "Play First");
    let played = until_called(&client, &mut harness, "query").join("\n");
    assert!(played.contains("First") && played.contains("| play"), "{played}");
    for (link, filter) in [("Hip Hop", "genre=\"Hip Hop\""), ("1990s", "year>=1990 year<2000")] {
        tab(&mut harness, "Library", "is your biggest genre");
        follow(&mut harness, link);
        assert_eq!((source(&harness), harness.app.browse.applied_filter.as_str()), (Source::Library, filter));
    }
}
