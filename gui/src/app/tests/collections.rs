//! The pages of artists and albums, the links to them, and the way back.

use cpui::{Key, Shortcut};

use super::features::{answer, until, until_called};
use super::*;
use crate::state::client::State;
use crate::theme::{size, space};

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
    let row = harness.all(Role::Row)[2].rect();
    let number = (row.x + size::COLUMN_GRIP + size::COLUMN_INDEX / 2.0, row.y + row.h / 2.0);
    harness.click_at(number);
    harness.scroll_at(number, 0.0, 700.0);
    harness.settle();
    assert_eq!(source(&harness), Source::Playlist("Mix".into()), "the click is on no link");
    let (place, chosen) = (harness.app.shared.here.scrolled, harness.app.browse.selection.rows.clone());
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
    assert_eq!(harness.app.browse.selection.rows, chosen);
    assert_eq!(harness.app.shared.here.scrolled, place);
}

/// Songs have answers of their own, so these come in turn. The mouse has a button to go back.
#[test]
fn back_leads_through_all_pages_and_past_a_deleted_playlist() {
    let (client, mut harness) = start_linked();
    for name in ["Discover", "Mix", "Statistics", "Library"] {
        harness.click(Role::Link, name);
    }
    wait(&mut harness, idle);
    answer(&client, "list", json!([]));
    client.answers.lock().unwrap().rotate_left(1);
    harness.app.shared.stale = true;
    wait(&mut harness, |gui| idle(gui) && gui.shared.known_playlists().is_empty());
    harness.ctx.input.back = true;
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

/// The lyrics move the names, so they are waited for. The link is the one in the bar below.
#[test]
fn the_song_that_plays_leads_to_its_artists() {
    let (client, mut harness) = start_linked();
    let mut now = json!({"type": "player", "player": "mpv", "state": "playing", "title": "First", "artist": "Juno, Milo",
                         "artists": ["Juno", "Milo"], "album": "Harbour \"live\"", "album_artist": "Juno",
                         "file": "First.mp3"});
    harness.click(Role::Button, "Now playing");
    client.say(now.clone());
    wait(&mut harness, |gui| gui.player.now.has_song() && !gui.words.is_new() && !gui.words.loading);
    follow(&mut harness, "Harbour \"live\"");
    assert_eq!((harness.app.page, source(&harness)), (Page::Tracks, harbour()));
    harness.click(Role::Link, "Statistics");
    follow(&mut harness, "Juno");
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

/// The page of Juno, who has this many albums and 30 songs, with five of them played most.
fn start_juno(albums: usize) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start_linked();
    let albums = (1..=albums).map(|i| {
        let mut album = album();
        album["name"] = json!(format!("Album {i}"));
        album
    });
    let songs: Vec<_> = (1..=30).map(|i| song(&format!("T{i}"))).collect();
    let page = json!({"name": "Juno Reed and the Harbour Lights", "albums": albums.collect::<Vec<_>>(),
        "most_played": songs[..5], "playlists": ["Mix", "Cooking on Sundays", "Late evening"], "songs": songs});
    answer(&client, "artist -- Juno", page);
    follow(&mut harness, "Juno");
    (client, harness)
}

/// Rows that are whole in the page.
fn whole_rows(harness: &Harness<Gui>, height: f32) -> usize {
    let below = height - size::PLAYER_BAR - space::PAGE;
    harness.all(Role::Row).iter().filter(|row| row.rect().y + row.rect().h <= below).count()
}

#[test]
fn the_switch_of_the_library_does_not_move() {
    let (client, mut harness) = start_linked();
    answer(&client, "artists", json!([]));
    answer(&client, "albums", json!([]));
    harness.click(Role::Link, "Library");
    wait(&mut harness, idle);
    for (width, height) in [(1200.0, 760.0), (900.0, 480.0)] {
        harness.resize(width, height);
        let mut places = Vec::new();
        for name in ["Artists", "Albums", "Songs"] {
            harness.click(Role::RadioButton, name);
            wait(&mut harness, idle);
            let at = harness.get(Role::RadioButton, "Albums").rect();
            places.push((at.x, at.y));
        }
        assert!(places.iter().all(|place| *place == places[0]), "{places:?}");
    }
}

#[test]
fn songs_stay_in_view_below_the_albums() {
    for albums in [1, 3, 5, 12] {
        let (_, mut harness) = start_juno(albums);
        for (width, height) in [(1200.0, 760.0), (1200.0, 640.0), (900.0, 619.0), (900.0, 480.0)] {
            harness.resize(width, height);
            harness.settle();
            let rows = whole_rows(&harness, height);
            assert!(rows >= 3, "{rows} rows with {albums} albums at {width}x{height}");
        }
    }
}

#[test]
fn a_low_window_has_the_albums_in_a_menu_and_the_whole_name() {
    let (_, mut harness) = start_juno(3);
    assert!(harness.find(Role::Button, "Albums").is_none());
    let name = "Juno Reed and the Harbour Lights";
    let roomy = harness.get(Role::Label, name).rect().w;
    harness.resize(900, 480);
    harness.settle();
    let low = harness.get(Role::Label, name).rect().w;
    assert!(low > roomy * 0.6, "{low} of {roomy}, in smaller letters");
    assert!(!shows(&harness, "Played most"));
    harness.click(Role::Button, "Albums");
    harness.click(Role::MenuItem, "Album 2 · 1995");
    assert_eq!(source(&harness), Source::Album { artist: "Juno".into(), album: "Album 2".into() });
}

/// It has one album, and one song played most.
#[test]
fn the_overview_is_as_tall_as_what_is_in_it() {
    let (_, mut few) = start_linked();
    follow(&mut few, "Juno");
    let (_, mut many) = start_juno(12);
    many.settle();
    let first = |harness: &Harness<Gui>| harness.all(Role::Row)[0].rect().y;
    assert!(first(&many) > first(&few) + 80.0);
    let played = many.all(Role::Label).iter().filter(|it| it.name() == Some("4 plays")).count();
    assert_eq!(played, 5);
}

#[test]
fn a_row_is_one_stop_for_tab_and_its_menu_leads_to_the_pages() {
    let (_, mut harness) = start_linked();
    let mut stops = Vec::new();
    for _ in 0..60 {
        harness.key(Key::Tab);
        stops.extend(harness.focused().and_then(|it| it.name().map(str::to_owned)));
    }
    assert!(
        !stops.iter().any(|name| ["Juno", "Milo", "Harbour \"live\""].contains(&name.as_str())),
        "{stops:?}"
    );
    choose(&mut harness, 1, "Go to artist");
    let on = |harness: &mut Harness<Gui>, name: &str| {
        for _ in 0..60 {
            if harness.focused().is_some_and(|it| it.name() == Some(name)) {
                return harness.key(Key::Enter);
            }
            harness.key(Key::Down);
            harness.settle();
        }
        panic!("the keyboard never reached {name}");
    };
    on(&mut harness, "Milo");
    wait(&mut harness, idle);
    assert_eq!(source(&harness), Source::Artist("Milo".into()));
    harness.shortcut(Shortcut::parse("alt-left").unwrap());
    wait(&mut harness, idle);
    choose(&mut harness, 1, "Go to album");
    wait(&mut harness, idle);
    assert_eq!(source(&harness), harbour());
}

/// An artist is as somebody typed it in a terminal.
#[test]
fn an_artist_or_album_that_plays_is_paused_and_found_again() {
    let (client, mut harness) = start_linked();
    let mut now = json!({"type": "player", "player": "mpv", "state": "playing", "title": "First", "artist": "Juno, Milo",
                         "artists": ["Juno", "Milo"], "album": "Harbour \"live\"", "album_artist": null,
                         "file": "First.mp3"});
    for (kind, name, link, page) in [
        ("artist", "juno", "Open juno", Source::Artist("juno".into())),
        ("album", "Harbour \"live\"", "Open Harbour \"live\"", harbour()),
    ] {
        harness.click(Role::Link, "Statistics");
        (now["source"], now["state"]) = (
            json!({"kind": kind, "name": name, "artist": (kind == "album").then_some("Juno")}),
            json!("playing"),
        );
        client.say(now.clone());
        wait(&mut harness, |gui| gui.player.source().as_ref() == Some(&page));
        for (width, height) in [(1200.0, 760.0), (900.0, 480.0)] {
            harness.resize(width, height);
            harness.settle();
            let (from, heart) =
                (harness.get(Role::Link, link).rect(), harness.get(Role::Button, "Like").rect());
            assert!(from.w > 40.0 && from.right() <= heart.x, "{from:?} {heart:?}");
            assert!(heart.right() <= harness.get(Role::Button, "Shuffle mode").rect().x, "{heart:?}");
        }
        harness.click(Role::Link, link);
        wait(&mut harness, idle);
        assert_eq!((harness.app.page, source(&harness)), (Page::Tracks, page));
        let pauses = |harness: &Harness<Gui>, name: &str| {
            harness.all(Role::Button).iter().filter(|it| it.name() == Some(name)).count()
        };
        assert_eq!(pauses(&harness, "Pause"), 2, "in the header and in the bar");
        now["state"] = json!("paused");
        client.say(now.clone());
        wait(&mut harness, |gui| gui.player.now.state == State::Paused);
        assert_eq!(pauses(&harness, "Pause"), 0);
    }
}

#[test]
fn the_statistics_have_each_album_once_as_tarab_counts_it() {
    let (client, mut harness) = start();
    let top = json!({"track": "Ann - One", "plays": 5, "file": "One.mp3"});
    answer(&client, "stats", json!({"total_plays": 9, "top_tracks": [top]}));
    let album = |name: &str, plays: usize| json!({"name": name, "artist": "Ann", "file": "One.mp3", "tracks": 3, "plays": plays});
    let mut albums = vec![album("Red", 7), album("Blue", 2), album("Never", 0)];
    answer(&client, "albums --sort=plays", json!(albums));
    harness.app.page = Page::Stats;
    until(&mut harness, "Records you keep coming back to");
    harness.settle();
    let cards = |harness: &Harness<Gui>, name: &str| {
        harness.all(Role::Button).iter().filter(|it| it.name() == Some(name)).count()
    };
    assert_eq!([cards(&harness, "Red, Ann"), cards(&harness, "Blue, Ann")], [1, 1]);
    assert_eq!(cards(&harness, "Never, Ann"), 0, "it was not played");

    albums.splice(2.., (0..20).map(|i| album(&format!("More {i}"), 1)));
    answer(&client, "albums --sort=plays", json!(albums));
    harness.app.model.stats.reload();
    until(&mut harness, "More 0");
    assert_eq!([cards(&harness, "More 5, Ann"), cards(&harness, "More 6, Ann")], [1, 0], "eight of them");
}
