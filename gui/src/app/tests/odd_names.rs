//! Long names, and names in other scripts, on every page and in a small window with large text: nothing is out of
//! reach, whatever a song is called. `MUSICCTL_PICTURES=FOLDER cargo test odd_names` makes pictures.

use super::features::answer;
use super::gallery::look_at_all;
use super::home::{page, section};
use super::player::report;
use super::*;

const LONG: &str = "Symphony No. 9 in D minor, Op. 125 “Choral”: IV. Finale. Presto – Allegro assai (Live at the \
                    Philharmonie, Remastered 2015 Anniversary Edition)";
const NAMES: [(&str, &str, &str); 4] = [
    (
        "London Philharmonic Orchestra, Bryn Terfel & The London Voices feat. Somebody Else",
        LONG,
        "Complete Works",
    ),
    ("فيروز", "نسّم علينا الهوى", "أندلسيات"),
    ("宇多田ヒカル", "真夏の通り雨", "Fantôme"),
    ("Donaudampfschifffahrtsgesellschaftskapitän", "Rindfleischetikettierungsüberwachungsaufgaben", ""),
];

fn song(i: usize) -> Value {
    let (artist, title, album) = NAMES[i % NAMES.len()];
    json!({"index": i + 1, "label": format!("{artist} - {title}"), "artist": artist, "artists": [artist],
           "title": title, "album": album, "album_artist": artist, "genre": "Rock", "year": 1990,
           "file": format!("{i}.mp3"), "duration": 36_000, "plays": 12_345, "tracks": 12_345, "albums": 1,
           "name": title, "seed": format!("{artist} - {title}"), "url": format!("https://youtu.be/{i:011}"),
           "current": i == 0, "position": i + 1, "id": format!("7-{i}"), "turn": i, "source": title,
           "played_at": "2026-01-01T10:00:00", "track": format!("{artist} - {title}")})
}

fn songs() -> Value {
    (0..12).map(song).collect()
}

fn playlists() -> Value {
    let mix = json!({"name": "Mix", "tracks": 12});
    let others = NAMES.iter().map(|(_, title, _)| json!({"name": title, "tracks": 12_345, "rule": title}));
    std::iter::once(mix).chain(others).collect()
}

fn smart() -> Value {
    NAMES.iter().map(|(_, title, _)| json!({"name": title, "tracks": 12_345, "built": true})).collect()
}

fn window() -> Harness<Gui> {
    let (client, mut harness) = start();
    let sections = [
        section("Often", "songs", &songs()),
        section("Records", "albums", &songs()),
        section("Yours", "playlists", &playlists()),
    ];
    let lines: Vec<_> = NAMES
        .iter()
        .enumerate()
        .map(|(n, (_, title, _))| json!({"start": n * 20, "end": n * 20 + 20, "text": title, "words": []}))
        .collect();
    let mut shown = song(0);
    shown["timed"] = json!(lines);
    let run = json!({"id": "1", "at": "2026-01-02T03:04:05+00:00", "origin": "gui", "command": "sync",
                     "title": LONG, "seconds": 1.0, "state": "failed", "error": LONG});
    for (command, data) in [
        ("home", page(&sections)),
        ("recommend last", json!({"recommendations": songs()})),
        ("activity", json!([run])),
        ("stats", json!({"total_plays": 9, "top_tracks": songs(), "top_artists": songs()})),
        ("history", json!({"plays": songs()})),
        ("smart list", smart()),
        ("show", shown),
        ("wrapped", serde_json::from_str(include_str!("year.json")).unwrap()),
        ("artists", songs()),
        ("albums", songs()),
        ("doctor", json!([{"check": "pins", "severity": "warning", "message": LONG}])),
        ("list", playlists()),
        ("list -", songs()),
        ("list --playlists", playlists()),
        ("player queue", songs()),
    ] {
        answer(&client, command, data);
    }
    harness.app.shared.activity.reload();
    harness.app.suggestions.reload();
    harness.app.model.home.reload();
    harness.app.shared.stale = true;
    let (artist, title, _) = NAMES[0];
    let source = json!({"kind": "playlist", "name": LONG});
    let now =
        json!({"title": title, "artist": artist, "file": "0.mp3", "source": source, "duration": 36_000.0});
    report(&client, &mut harness, now);
    harness
}

#[track_caller]
fn assert_nothing_is_past_the_edge(harness: &Harness<Gui>, width: f32, what: &str) {
    for role in [Role::Button, Role::RadioButton, Role::Tab, Role::Switch, Role::ComboBox, Role::TextInput] {
        for it in harness.all(role) {
            let rect = it.rect();
            assert!(rect.right() <= width + 1.0, "{what}: {:?} ends at {}", it.name(), rect.right());
        }
    }
}

#[test]
fn every_page_holds_long_names_and_other_scripts() {
    let mut harness = window();
    for ((w, h), large, name) in
        [((1200, 760), 1.0, "usual"), ((900, 480), 1.0, "small"), ((900, 480), 1.6, "large")]
    {
        harness.resize(w, h);
        harness.ctx.set_system_text_scale(large);
        look_at_all(&mut harness, &format!("names-{name}"), |harness, page| {
            if page == Page::Home {
                return;
            }
            assert_nothing_is_past_the_edge(harness, w as f32, &format!("{page:?}, {name}"));
            assert!(!shows(harness, "Unexpected answer"), "{page:?}: the test tells it nonsense");
        });
    }
}

#[test]
fn every_page_without_anything() {
    let (client, mut harness) = start();
    for command in ["list", "artists", "albums", "smart list", "history", "doctor", "player queue"] {
        answer(&client, command, json!([]));
    }
    answer(&client, "home", json!({"greeting": "Good evening", "songs": 0, "plays": 0, "sections": []}));
    harness.app.browse.source = Source::Library;
    harness.app.model.home.reload();
    harness.app.shared.stale = true;
    wait(&mut harness, idle);
    look_at_all(&mut harness, "nothing", |_, _| {});
}
