//! A song that nobody can be sure of: from the words that somebody types to the result that they choose.

use super::features::{answer, until, until_called};
use super::*;

const FIRST: &str = "https://www.youtube.com/watch?v=aaaaaaaaaaa";
const SECOND: &str = "https://www.youtube.com/watch?v=bbbbbbbbbbb";
const WORDS: &str = "mira wgz";

/// The answer to `add` when no result is surely the song. The first result has a picture.
fn unsure() -> Value {
    let icon = concat!(env!("CARGO_MANIFEST_DIR"), "/assets/icon.png");
    let choices = json!([
        {"title": "Bahr", "channel": "Mira", "seconds": 231, "url": FIRST, "why": "", "cover": icon},
        {"title": "Bahr (Live)", "channel": "Someone", "seconds": 300, "url": SECOND, "why": "it is “live”", "cover": null},
    ]);
    let why = format!("No result is surely “{WORDS}”. Choose one.");
    let row =
        json!({"song": WORDS, "why": why, "playlist": "Mix", "artist": "", "title": "", "choices": choices});
    json!({"ok": false, "data": {"track": null, "choices": choices, "not_downloaded": [row]},
        "error": {"type": "ExitCode", "message": why, "exit_code": 1}, "meta": {"warnings": []}})
}

fn added() -> Value {
    json!({"track": "Mira - Bahr.mp3", "results": [{"playlist": "Mix", "status": "added", "position": 4}]})
}

fn job(harness: &Harness<Gui>) -> Value {
    json!(harness.app.shared.jobs.all()[0].number)
}

#[test]
fn some_words_become_a_song_in_the_playlist() {
    for (setup, (width, height), look) in [
        (Setup::new(), (1200, 760), "light"),
        (Setup::new().theme(theme::dark(Tint::default())), (900, 480), "dark"),
    ] {
        let (client, mut harness) = start_with(setup);
        harness.resize(width, height);
        client.ended.lock().unwrap().push((json!(0), json!({"ok": true, "meta": {"warnings": []}})));
        harness.click(Role::Link, "Discover");
        harness.click(Role::Tab, "Add a song");
        harness.settle();
        harness.click(Role::ComboBox, "Playlist");
        harness.type_text("Mix");
        harness.key(cpui::Key::Enter);
        harness.click(Role::TextInput, "Song");
        harness.type_text(WORDS);
        harness.key(cpui::Key::Enter);
        draw_until(&mut harness, "the search", |harness| {
            harness.app.shared.jobs.all().first().is_some_and(crate::state::jobs::Job::can_cancel)
        });
        assert_eq!(calls(&client), [format!("add --playlist=Mix -- {WORDS}")]);
        let number = job(&harness);
        client.say(json!({"type": "progress", "job": number, "done": 2, "total": 100, "message": "Searching YouTube"}));
        draw_until(&mut harness, "what it does", |harness| shows(harness, "Searching YouTube"));
        picture(&harness, &format!("pick-searching-{look}"));
        let cancel = format!("Cancel Add {WORDS}");
        let buttons = harness.all(Role::Button);
        let there = buttons.iter().filter(|it| it.name().is_some_and(|name| name == cancel)).count();
        assert!(there >= 1, "beside what it does, and in the sidebar if there is room");

        client.say(json!({"type": "finished", "job": number, "envelope": unsure()}));
        until(&mut harness, "Mira · 3:51");
        harness.settle();
        picture(&harness, &format!("pick-results-{look}"));
        assert!(shows(&harness, "Someone · 5:00 · it is “live”"));
        assert!(harness.find(Role::Button, "Show").is_none(), "the list is here, no message covers it");
        assert_eq!(harness.get(Role::TextInput, "Song").node.value(), Some(WORDS), "not typed twice");

        client.ended.lock().unwrap().clear();
        harness.click(Role::Button, "Preview: Bahr");
        let heard = until_called(&client, &mut harness, "play");
        assert_eq!(heard, [format!("play --background --start=1 --url {FIRST}")]);
        answer(&client, "add", added());
        harness.click(Role::Button, "Add Bahr Mira");
        assert_eq!(until_called(&client, &mut harness, "add"), [format!("add --playlist=Mix -- {FIRST}")]);
        until(&mut harness, "Added Bahr to Mix");
        harness.settle();
        picture(&harness, &format!("pick-added-{look}"));
        assert!(!shows(&harness, "Mira · 3:51"));
        assert_eq!(harness.get(Role::TextInput, "Song").node.value().unwrap_or_default(), "");
        harness.click(Role::Button, "Open");
        wait(&mut harness, |gui| gui.browse.source == Source::Playlist("Mix".into()));
    }
}

#[test]
fn the_same_list_is_in_the_activity() {
    let (client, mut harness) = start();
    client.answers.lock().unwrap().insert(0, ("add".into(), unsure()));
    harness.app.page = Page::Activity;
    harness.app.shared.send(Box::new(|model, ui| {
        model.shared.add_song(ui, WORDS, "Mix");
    }));
    until(&mut harness, "Mira · 3:51");
    harness.settle();
    picture(&harness, "pick-activity");
    assert!(!shows(&harness, "Results") && !shows(&harness, FIRST), "nothing for a terminal");
    assert!(harness.all(Role::Alert).is_empty(), "nothing is red");
    calls(&client);
    client.answers.lock().unwrap().clear();
    answer(&client, "add", added());
    harness.click(Role::Button, "Add Bahr (Live) Someone");
    assert_eq!(until_called(&client, &mut harness, "add"), [format!("add --playlist=Mix -- {SECOND}")]);
    until(&mut harness, "Another result was added");
}

#[test]
fn without_a_network_the_words_stay_and_can_be_tried_again() {
    let (client, mut harness) = start();
    let why = "YouTube does not answer. Is there a network?";
    let envelope = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "MusicctlError", "message": why, "exit_code": 1}});
    client.answers.lock().unwrap().insert(0, ("add".into(), envelope));
    harness.click(Role::Link, "Discover");
    harness.click(Role::Tab, "Add a song");
    harness.settle();
    harness.click(Role::ComboBox, "Playlist");
    harness.type_text("Mix");
    harness.key(cpui::Key::Enter);
    harness.click(Role::TextInput, "Song");
    harness.type_text(WORDS);
    harness.key(cpui::Key::Enter);
    until(&mut harness, why);
    harness.settle();
    calls(&client);
    harness.click(Role::Button, "Add");
    assert_eq!(until_called(&client, &mut harness, "add"), [format!("add --playlist=Mix -- {WORDS}")]);
}

#[test]
fn a_result_makes_the_new_playlist_and_the_field_has_its_name() {
    let (client, mut harness) = start();
    client.answers.lock().unwrap().insert(
        0,
        ("add".into(), {
            let mut answer = unsure();
            answer["data"]["not_downloaded"][0]["playlist"] = "Road/trip".into();
            answer
        }),
    );
    harness.click(Role::Link, "Discover");
    harness.click(Role::Tab, "Add a song");
    harness.settle();
    harness.click(Role::ComboBox, "Playlist");
    harness.type_text("Road/trip");
    harness.key(cpui::Key::Enter);
    harness.click(Role::TextInput, "Song");
    harness.type_text(WORDS);
    harness.key(cpui::Key::Enter);
    until(&mut harness, "Mira · 3:51");
    harness.settle();
    assert_eq!(harness.get(Role::ComboBox, "Playlist").node.value(), Some("Road/trip (new)"));
    answer(&client, "list", json!([{"name": "Mix", "tracks": 3}, {"name": "Road_trip", "tracks": 1}]));
    let results = json!([{"playlist": "Road_trip", "status": "added", "position": 1}]);
    answer(&client, "add", json!({"track": "Mira - Bahr.mp3", "results": results}));
    harness.click(Role::Button, "Add Bahr Mira");
    until(&mut harness, "Added Bahr to Road_trip");
    wait(&mut harness, idle);
    assert_eq!(harness.get(Role::ComboBox, "Playlist").node.value(), Some("Road_trip"));
}
