//! Songs that were not downloaded, and the results to choose from.

use super::features::{answer, until, until_called};
use super::*;
use crate::state::playlists::Import;

const LIVE: &str = "https://www.youtube.com/watch?v=aaaaaaaaaaa";
const OTHER: &str = "https://www.youtube.com/watch?v=bbbbbbbbbbb";

fn choices() -> Value {
    json!([
        {"title": "ميرا - بحر", "channel": "Mira", "seconds": 231, "url": LIVE, "why": "its title is in other letters"},
        {"title": "Mira - Bahr (Live)", "channel": "Someone", "seconds": 0, "url": OTHER, "why": "it is “live”"},
        {"title": "Gone", "channel": "", "seconds": 0, "url": "", "why": "another title"},
    ])
}

/// A command that found something wrong, with what it answers.
fn partly(client: &Fake, line: &str, data: Value) {
    let envelope = json!({"ok": false, "data": data, "meta": {"warnings": ["No search result is it."]},
        "error": {"type": "ExitCode", "message": "No search result is it.", "exit_code": 1}});
    client.answers.lock().unwrap().insert(0, (line.into(), envelope));
}

/// "Add a song", after a search for "Mira - Bahr" that found nothing that is surely it.
fn refused() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    let row = json!({"song": "Mira - Bahr", "why": "No search result is it.", "playlist": "Mix", "choices": choices()});
    let data = json!({"track": null, "choices": choices(), "not_downloaded": [row]});
    partly(&client, "add --playlist=Mix -- Mira", data);
    harness.app.shared.send(Box::new(|model, ui| {
        model.shared.add_song(ui, "Mira - Bahr", "Mix");
    }));
    until(&mut harness, "Not downloaded: Mira - Bahr");
    harness.settle();
    calls(&client);
    harness.click(Role::Button, "Show");
    harness.settle();
    (client, harness)
}

#[test]
fn a_song_that_is_not_surely_found_has_results_to_choose_from() {
    let (client, mut harness) = refused();
    assert_eq!(harness.app.page, Page::Discover);
    picture(&harness, "refused");
    assert!(shows(&harness, "Mira · 3:51 · its title is in other letters"));
    assert!(shows(&harness, "Someone · it is “live”"));
    assert!(harness.find(Role::Button, "Add Gone").is_none(), "it has no address");
    assert!(calls(&client).is_empty(), "nothing is downloaded by itself");
    harness.click(Role::Button, "Add Mira - Bahr (Live) Someone");
    let asked = until_called(&client, &mut harness, "add");
    assert_eq!(asked, [format!("add --playlist=Mix -- {OTHER}")]);
    until(&mut harness, "Finished: Add another result for Mira - Bahr");
    assert!(harness.app.shared.refusals.list.is_empty());
}

#[test]
fn a_choice_that_fails_stays_on_the_list_until_it_is_taken_off() {
    let (client, mut harness) = refused();
    let gone = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "RuntimeError", "message": "Video unavailable", "exit_code": 1}});
    client.answers.lock().unwrap().insert(0, (format!("add --playlist=Mix -- {OTHER}"), gone));
    harness.click(Role::Button, "Add Mira - Bahr (Live) Someone");
    until(&mut harness, "Video unavailable");
    harness.settle();
    assert_eq!(harness.app.shared.refusals.list.len(), 1);
    harness.click(Role::Button, "Forget Mira - Bahr");
    harness.settle();
    assert!(!shows(&harness, "its title is in other letters"));
    let song = serde_json::from_value(json!({"song": "Mira - Bahr", "playlist": "Mix"})).unwrap();
    assert!(!harness.app.shared.refusals.is_settled(&song), "a sync that misses it still says so");
}

#[test]
fn the_songs_that_an_import_did_not_find_are_there_too() {
    let (client, mut harness) = start();
    let row = |song: &str, choices: Value| {
        let (artist, title) = song.split_once(" - ").unwrap();
        json!({"song": song, "why": "No result is it.", "artist": artist, "title": title, "choices": choices})
    };
    partly(
        &client,
        "import",
        json!({"songs": null, "imports": [
        {"playlist": "Party", "failed": [row("Mira - Bahr", choices()), row("Juno - Tide", json!([]))]}]}),
    );
    let import = Import { files: vec!["/a/Party.m3u8".into()], name: "Party".into(), ..Import::default() };
    harness.app.shared.send(Box::new(move |model, ui| model.shared.import_playlists(ui, &import)));
    until(&mut harness, "2 songs were not downloaded");
    harness.settle();
    harness.click(Role::Button, "Show");
    harness.settle();
    assert!(shows(&harness, "For Party") && shows(&harness, "Nothing close to it was found."));
    calls(&client);
    harness.click(Role::Button, "Add ميرا - بحر Mira");
    let asked = until_called(&client, &mut harness, "add");
    assert_eq!(asked, [format!("add --playlist=Party --artist=Mira --title=Bahr -- {LIVE}")]);
}

/// The song is added with its name, so that the next sync knows the file. When the next sync misses it again,
/// it is back.
#[test]
fn what_a_sync_misses_is_among_the_problems_and_keeps_its_name() {
    let (client, mut harness) = start();
    let mut song = json!({"song": "Mira - Bahr", "why": "spotDL found another one", "url": LIVE, "playlist": "Mix",
                          "command": "", "artist": "Mira", "title": "Bahr"});
    let finding = json!({"check": "missing-songs", "severity": "warning", "message": "Mira - Bahr: …", "subject": "",
                         "fixable": false, "song": song});
    let other = json!({"severity": "error", "message": "mpv is missing", "fixable": false, "song": null});
    answer(&client, "doctor", json!({"findings": [other, finding]}));
    song["skipped"] = false.into();
    partly(&client, "sync", json!({"reports": [{"not_downloaded": [song]}]}));
    open_tool(&mut harness, "Sync and services");
    harness.click(Role::Button, "Sync everything");
    until(&mut harness, "1 song could not be downloaded");
    harness.settle();
    harness.click(Role::Button, "Show");
    until(&mut harness, "spotDL found another one");
    harness.settle();
    picture(&harness, "missing-songs");
    assert!(shows(&harness, "mpv is missing"));
    calls(&client);
    harness.click(Role::Button, "Add The closest result");
    let asked = until_called(&client, &mut harness, "add");
    assert_eq!(asked, [format!("add --playlist=Mix --artist=Mira --title=Bahr -- {LIVE}")]);
    until(&mut harness, "Finished: Add another result");
    harness.settle();
    assert!(!shows(&harness, "spotDL found another one"));
    harness
        .app
        .shared
        .send(Box::new(|model, ui| _ = model.shared.sync(ui, "Sync again", vec!["sync".into()])));
    until(&mut harness, "spotDL found another one");
}

#[test]
fn a_song_that_the_service_has_no_link_for_is_shown_with_its_reason() {
    let (client, mut harness) = start();
    answer(&client, "doctor", json!({"findings": []}));
    let song = json!({"song": "Home - Demo", "why": "Spotify has no link for it", "url": "", "playlist": "Mix",
                      "command": "musicctl add LINK -p Mix", "artist": "Home", "title": "Demo", "skipped": true});
    answer(&client, "sync", json!({"reports": [{"source": "spotify", "not_downloaded": [song]}]}));
    harness.app.shared.send(Box::new(|model, ui| _ = model.shared.sync(ui, "Sync", vec!["sync".into()])));
    until(&mut harness, "Still missing: 1 song");
    harness.settle();
    harness.click(Role::Button, "Show");
    until(&mut harness, "Spotify has no link for it");
    harness.settle();
    picture(&harness, "no-link");
    assert!(shows(&harness, "Home - Demo") && !shows(&harness, "No problems"));
    assert!(!shows(&harness, "Add this one") && !shows(&harness, "Nothing close to it was found."));
}

#[test]
fn a_service_that_gave_nothing_is_told_beside_a_missing_song() {
    let (client, mut harness) = start();
    let song = json!({"song": "Mira - Bahr", "why": "", "url": "", "playlist": "Mix", "skipped": false});
    let reports = json!([{"source": "spotify", "not_downloaded": [song]},
                         {"source": "ytmusic", "fetched_nothing": true, "not_downloaded": []}]);
    partly(&client, "sync", json!({"reports": reports}));
    harness.app.shared.send(Box::new(|model, ui| _ = model.shared.sync(ui, "Sync", vec!["sync".into()])));
    until(&mut harness, "1 song could not be downloaded");
    until(&mut harness, "Problems: Sync");
}

#[test]
fn a_name_that_musicctl_refuses_says_why_below_it_until_it_is_another() {
    let (client, mut harness) = super::features::start_smart();
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []}, "error": {"type": "NameTakenError",
        "message": "There is a playlist 'Road_trip'. The rule would replace its songs.\nUse --overwrite.", "exit_code": 2}});
    client.answers.lock().unwrap().insert(0, ("smart save".into(), refused));
    harness.click(Role::Button, "New smart playlist");
    harness.click(Role::MenuItem, "Forgotten");
    harness.settle();
    harness.click(Role::TextInput, "Name");
    harness.shortcut(cpui::Shortcut::command('a'));
    harness.type_text("Road/trip");
    harness.settle();
    harness.click(Role::Button, "Save and build");
    let reason = |harness: &Harness<Gui>| harness.get(Role::TextInput, "Name").node.description();
    draw_until(&mut harness, "the reason", |harness| {
        reason(harness).as_deref()
            == Some("There is a playlist 'Road_trip'. The rule would replace its songs.")
    });
    assert!(harness.get(Role::Button, "Save and build").node.is_disabled());
    harness.click(Role::TextInput, "Name");
    harness.type_text("s");
    harness.settle();
    assert_eq!(reason(&harness), None);
    assert!(!harness.get(Role::Button, "Save and build").node.is_disabled());
}
