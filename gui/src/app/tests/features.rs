//! Accounts, activity, smart playlists and queries, through the window.

use super::*;

/// What a command that starts with `line` returns from now on.
pub fn answer(client: &Fake, line: &str, data: Value) {
    let envelope = json!({"ok": true, "data": data, "error": null, "meta": {"warnings": []}});
    client.answers.lock().unwrap().insert(0, (line.into(), envelope));
}

pub fn until(harness: &mut Harness<Gui>, text: &str) {
    draw_until(harness, text, |harness| shows(harness, text));
}

/// Waits for `line` among the calls and for what it changes; returns those since the last time.
pub fn until_called(client: &Fake, harness: &mut Harness<Gui>, line: &str) -> Vec<String> {
    let called = || client.calls.lock().unwrap().iter().any(|call| call.starts_with(line));
    draw_until(harness, line, |harness| {
        let shared = &harness.app.shared;
        called() && shared.jobs.running() == 0 && !shared.editing
    });
    harness.settle();
    calls(client)
}

fn entry(id: &str, origin: &str, command: &str, title: &str, state: &str) -> Value {
    json!({"id": id, "at": "2026-01-02T03:04:05+00:00", "origin": origin, "command": command,
           "title": title, "seconds": 2.0, "state": state, "error": null, "summary": null})
}

fn account(service: &str, state: &str, name: Value, detail: Value) -> Value {
    let confirmed = state == "connected" && !name.is_null();
    json!({"service": service, "state": state, "account": name, "detail": detail, "confirmed": confirmed})
}

fn open_accounts(client: &Fake, harness: &mut Harness<Gui>, saved: &Value, checked: &Value) {
    answer(client, "auth status", saved.clone());
    answer(client, "auth status --check", checked.clone());
    harness.click(Role::Link, "Settings");
    settings::open_group(harness, "Accounts");
}

#[test]
fn accounts_tell_what_is_saved_and_then_what_the_services_say() {
    let (client, mut harness) = start();
    let saved = json!([
        account("spotify", "connected", Value::Null, Value::Null),
        account("ytmusic", "disconnected", Value::Null, Value::Null),
        account("lastfm", "unconfigured", Value::Null, "No API key".into())
    ]);
    let mut checked = saved.clone();
    checked[0] = account("spotify", "expired", Value::Null, "It was revoked".into());
    open_accounts(&client, &mut harness, &saved, &checked);
    until(&mut harness, "Login expired");
    for text in ["It was revoked", "Not connected", "Not set up", "No API key"] {
        assert!(shows(&harness, text), "{text}");
    }
    assert!(harness.find(Role::Button, "Log in to Last.fm").is_none());
    let asked: Vec<_> = calls(&client).into_iter().filter(|line| line.starts_with("auth")).collect();
    assert_eq!(asked, ["auth status", "auth status --check"]);
}

/// From the login to its playlists, also when the service cannot be asked at first.
#[test]
fn from_a_login_to_its_playlists() {
    let (client, mut harness) = start();
    let none = json!([account("ytmusic", "disconnected", Value::Null, Value::Null)]);
    open_accounts(&client, &mut harness, &none, &none);
    until(&mut harness, "Not connected");
    answer(&client, "auth ytmusic --start", json!({"instructions": "for a terminal"}));
    harness.click(Role::Button, "Log in to YouTube Music");
    until(&mut harness, "5. Come back");
    harness.settle();
    let saved = json!([account("ytmusic", "connected", Value::Null, "YouTube does not answer.".into())]);
    answer(&client, "auth ytmusic", json!({"ok": true}));
    answer(&client, "auth status", saved.clone());
    answer(&client, "auth status --check", saved);
    harness.click(Role::PasswordInput, "What you copied");
    harness.type_text("cookie: made-up");
    harness.click(Role::Button, "Finish");
    until(&mut harness, "Saved, not confirmed");
    assert!(shows(&harness, "YouTube does not answer."));
    until(&mut harness, "Your login to YouTube Music is saved");
    assert!(harness.find(Role::Button, "Sync your playlists from YouTube Music").is_none());
    harness.settle();
    picture(&harness, "login-not-confirmed");

    let confirmed = json!([account("ytmusic", "connected", "Mira".into(), Value::Null)]);
    answer(&client, "auth status --check", confirmed);
    harness.click(Role::Button, "Check the login to YouTube Music again");
    until(&mut harness, "Connected as Mira");
    harness.settle();
    picture(&harness, "login-confirmed");
    harness.click(Role::Button, "Sync your playlists from YouTube Music");
    until(&mut harness, "Only YouTube Music");
    assert!(shows(&harness, "takes all playlists of your account"), "it says so before the click");
}

#[test]
fn logging_out_asks_and_a_login_elsewhere_is_noticed() {
    let (client, mut harness) = start();
    let connected = json!([account("spotify", "connected", "me".into(), Value::Null)]);
    let gone = json!([account("spotify", "disconnected", Value::Null, Value::Null)]);
    open_accounts(&client, &mut harness, &connected, &connected);
    until_called(&client, &mut harness, "auth status --check");
    until(&mut harness, "Connected as me");
    harness.click(Role::Button, "Log out of Spotify");
    harness.click(Role::Button, "Stay logged in");
    harness.settle();
    assert!(calls(&client).is_empty());

    answer(&client, "auth status", gone);
    harness.click(Role::Button, "Log out of Spotify");
    harness.click(Role::Button, "Log out now");
    until(&mut harness, "Not connected");
    assert_eq!(calls(&client)[0], "auth spotify --logout");

    answer(&client, "auth status", connected);
    let login = entry("1", "terminal", "auth spotify --finish ***", "Log in to Spotify", "done");
    client.say(json!({"type": "activity", "entry": login}));
    until(&mut harness, "Connected as me");
}

/// It moves the other button.
#[test]
fn every_service_has_its_own_login() {
    let (client, mut harness) = start();
    let none = json!([
        account("spotify", "disconnected", Value::Null, Value::Null),
        account("lastfm", "disconnected", Value::Null, Value::Null)
    ]);
    open_accounts(&client, &mut harness, &none, &none);
    answer(&client, "auth spotify --start", json!({"url": "https://one"}));
    answer(&client, "auth lastfm --start", json!({"url": "https://two"}));
    until(&mut harness, "Not connected");
    harness.click(Role::Button, "Log in to Spotify");
    until(&mut harness, "https://one");
    harness.settle();
    harness.click(Role::Button, "Log in to Last.fm");
    until(&mut harness, "https://two");
    assert!(shows(&harness, "https://one"), "the other login is still there");
}

/// The job of this window and its entry in the log are one run.
#[test]
fn activity_shows_every_place_and_each_run_once() {
    let (client, mut harness) = start();
    open_tool(&mut harness, "Activity");
    until(&mut harness, "Nothing has run yet");
    let sync =
        |state| json!({"type": "activity", "entry": entry("a", "timer", "sync", "Nightly sync", state)});
    client.say(sync("running"));
    until(&mut harness, "Nightly sync");
    assert!(shows(&harness, "Timer · started"));
    assert!(shows(&harness, "so far"));
    client.say(sync("failed"));
    until(&mut harness, "Failed");
    assert_eq!(harness.app.shared.runs().len(), 1, "the same run");

    open_tool(&mut harness, "Sync and services");
    harness.click(Role::Button, "Sync everything");
    wait(&mut harness, |gui| gui.shared.jobs.running() == 0);
    let mut own = entry("1", "gui", "sync", "Sync every source", "done");
    own["at"] = json!(iso(harness.app.shared.jobs.all()[0].started));
    client.say(json!({"type": "activity", "entry": own}));
    wait(&mut harness, |gui| gui.shared.runs().iter().any(|run| run.job.is_some() && run.entry.is_some()));
    assert_eq!(harness.app.shared.runs().len(), 2);
}

/// An entry of `minutes` ago, of kind `task`.
pub fn recent(id: &str, minutes: f64, command: &str, title: &str, error: Value) -> Value {
    let mut entry = entry(id, "timer", command, title, if error.is_null() { "done" } else { "failed" });
    entry["at"] = json!(iso(crate::text::now() - minutes * 60.0));
    entry["error"] = error;
    entry["kind"] = json!("task");
    entry["args"] = command.split(' ').collect();
    entry
}

#[test]
fn failures_are_counted_grouped_and_done_again() {
    let (client, mut harness) = start();
    let mut runs = json!([
        recent("1", 0.1, "backup", "Made a backup", Value::Null),
        recent("2", 0.2, "sync spotify", "Sync Spotify", "No network".into()),
        recent("3", 0.3, "sync spotify", "Sync Spotify", "No network".into()),
        recent("4", 0.4, "scrobble", "Submit new plays", "Last.fm is not authorised.".into()),
    ]);
    runs[3]["action"] = "login_lastfm".into();
    answer(&client, "activity", runs);
    harness.app.shared.activity.reload();
    open_tool(&mut harness, "Activity");
    until(&mut harness, "Timer · 2 times, last just now");
    let badge = |harness: &Harness<Gui>| {
        harness.get(Role::RadioButton, "Failed").node.description().map(str::to_owned)
    };
    assert_eq!(badge(&harness).as_deref(), Some("3"));
    harness.click(Role::RadioButton, "Failed");
    harness.settle();
    assert!(!shows(&harness, "Made a backup"));
    harness.click(Role::RadioButton, "All");
    harness.settle();
    assert_eq!(badge(&harness), None, "they were seen");

    calls(&client);
    harness.click(Role::Button, "Try again: Sync Spotify");
    wait(&mut harness, |gui| gui.shared.jobs.all().first().is_some_and(|job| job.result.is_some()));
    assert_eq!(calls(&client), ["sync spotify"]);
    harness.click(Role::Button, "Open Accounts");
    harness.settle();
    assert_eq!(harness.app.page, Page::Settings);
}

/// Seconds since 1970 as musicctl writes them, for times of today.
fn iso(time: f64) -> String {
    let days = (time / 86_400.0).floor();
    let (mut year, mut day) = (1970, days as i64);
    let length = |year: i64| if year % 4 == 0 && (year % 100 != 0 || year % 400 == 0) { 366 } else { 365 };
    while day >= length(year) {
        day -= length(year);
        year += 1;
    }
    let months = [31, length(year) - 337, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    let mut month = 0;
    while day >= months[month] {
        day -= months[month];
        month += 1;
    }
    let rest = time - days * 86_400.0;
    let (hours, minutes) = ((rest / 3600.0) as u32, (rest / 60.0) as u32 % 60);
    format!("{year}-{:02}-{:02}T{hours:02}:{minutes:02}:{:06.3}+00:00", month + 1, day + 1, rest % 60.0)
}

/// The job does not end by itself.
#[test]
fn a_job_cannot_be_started_twice() {
    let (client, mut harness) = start();
    client.ended.lock().unwrap().push((json!(1), json!({"ok": true, "meta": {"warnings": []}})));
    open_tool(&mut harness, "Sync and services");
    for _ in 0..3 {
        harness.click(Role::Button, "Sync everything");
        harness.frame();
    }
    assert_eq!(harness.app.shared.jobs.running(), 1);
}

/// A window with the rules "Built" and "New", of which only the first was built.
pub fn start_smart() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(
        &client,
        "smart list",
        json!([{"name": "Built", "tracks": 4, "played_min": 3, "limit": 50, "sort": "plays"},
        {"name": "New", "tracks": null, "genre": ["Jazz"]}]),
    );
    answer(
        &client,
        "smart starters",
        json!([{"name": "Forgotten", "about": "Long ago", "rule": {"played_min": 3}}]),
    );
    answer(&client, "smart preview", json!({"": ["A - One", "B - Two"]}));
    answer(&client, "smart save", json!({"name": "Mine"}));
    answer(&client, "smart refresh", json!([{"name": "New", "tracks": 2}]));
    harness.click(Role::Link, "Playlists");
    harness.click(Role::Button, "Smart playlists");
    until(&mut harness, "Not built yet");
    harness.settle();
    calls(&client);
    (client, harness)
}

#[test]
fn opening_a_rule_that_was_never_built_builds_it() {
    let (client, mut harness) = start_smart();
    assert!(shows(&harness, "Played at least 3 times; at most 50, most played first"));
    answer(&client, "list -- New", json!([]));
    answer(&client, "list", json!([{"name": "New", "tracks": 2}]));
    harness.click(Role::Button, "Build and open New");
    wait(&mut harness, |gui| gui.browse.source == Source::Playlist("New".into()));
    assert!(calls(&client).contains(&"smart refresh -- New".to_owned()));
    assert_eq!(harness.app.page, Page::Tracks);
}

#[test]
fn a_rule_is_previewed_while_it_is_written_then_saved_and_built() {
    let (client, mut harness) = start_smart();
    harness.click(Role::Button, "New smart playlist");
    draw_until(&mut harness, "the rules", |harness| harness.find(Role::MenuItem, "Forgotten").is_some());
    harness.settle();
    harness.click(Role::MenuItem, "Forgotten");
    harness.settle();
    harness.advance(Duration::from_secs(1));
    until(&mut harness, "Two");
    let preview = until_called(&client, &mut harness, "smart preview");
    let preview = preview.iter().rfind(|line| line.starts_with("smart preview --rule=")).unwrap();
    assert!(preview.contains(r#""played_min":3"#), "{preview}");

    harness.click(Role::TextInput, "Name");
    harness.shortcut(cpui::Shortcut::command('a'));
    harness.type_text("built");
    harness.settle();
    harness.click(Role::Button, "Save and build");
    harness.click(Role::TextInput, "Name");
    assert!(!calls(&client).iter().any(|line| line.starts_with("smart save")), "the name is taken");
    harness.shortcut(cpui::Shortcut::command('a'));
    harness.type_text("mix");
    harness.settle();
    assert!(shows(&harness, "There is a playlist of this name. The rule would replace its songs."));
    harness.shortcut(cpui::Shortcut::command('a'));
    harness.type_text("Mine");
    harness.settle();
    harness.click(Role::Button, "Save and build");
    let lines = until_called(&client, &mut harness, "smart refresh");
    let saved = lines.iter().find(|line| line.starts_with("smart save")).unwrap();
    assert!(saved.ends_with("-- Mine") && saved.contains(r#""played_min":3"#), "{saved}");
    assert!(lines.contains(&"smart refresh -- Mine".to_owned()));
}

#[test]
fn a_rule_is_deleted_alone_unless_the_playlist_is_chosen_too() {
    let (client, mut harness) = start_smart();
    harness.click(Role::Button, "More about Built");
    harness.click(Role::MenuItem, "Delete rule…");
    harness.click(Role::Button, "Delete");
    assert!(
        until_called(&client, &mut harness, "smart delete").contains(&"smart delete -- Built".to_owned())
    );
    wait(&mut harness, idle);
    harness.click(Role::Button, "More about Built");
    harness.click(Role::MenuItem, "Delete rule…");
    harness.click(Role::CheckBox, "Also delete the playlist");
    harness.click(Role::Button, "Delete");
    let lines = until_called(&client, &mut harness, "smart delete");
    assert!(lines.contains(&"smart delete --playlist -- Built".to_owned()), "{lines:?}");
}

/// A window with the result of `query`, whose stages are `(name, kind)`.
pub fn start_query(query: &str, stages: &[(&str, &str)]) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    let row = |title| {
        json!({"index": 1, "label": title, "artist": "A", "title": title, "file": format!("{title}.mp3"),
               "duration": 60})
    };
    let stages: Vec<_> =
        stages.iter().map(|(stage, kind)| json!({"stage": stage, "kind": kind, "args": {}})).collect();
    answer(&client, "query", json!({"tracks": [row("Two"), row("One")], "actions": []}));
    answer(&client, "query --explain", json!({"statements": [{"statement": query, "stages": stages}]}));
    open_tool(&mut harness, "Query");
    harness.click(Role::MultilineTextInput, "Query");
    harness.type_text(query);
    harness.click(Role::Button, "Run");
    until(&mut harness, "2 songs");
    calls(&client);
    (client, harness)
}

#[test]
fn the_result_of_a_harmless_query_is_played_in_its_order() {
    let (client, mut harness) =
        start_query("library | sort title;", &[("library", "source"), ("sort", "transform")]);
    harness.click(Role::Button, "Play");
    let lines = until_called(&client, &mut harness, "query -- ");
    assert!(lines.contains(&"query -- library | sort title | play --background".to_owned()), "{lines:?}");
}

#[test]
fn songs_without_a_file_can_be_saved_but_not_played() {
    let (client, mut harness) = start();
    let online =
        json!({"index": 1, "label": "One", "artist": "A", "title": "One", "file": "", "duration": 60});
    answer(&client, "query -- search", json!({"tracks": [online]}));
    open_tool(&mut harness, "Query");
    harness.click(Role::MultilineTextInput, "Query");
    harness.type_text("search youtube one");
    harness.click(Role::Button, "Run");
    draw_until(&mut harness, "the song", |harness| harness.find(Role::Button, "Save as playlist…").is_some());
    assert!(harness.get(Role::Button, "Play").node.is_disabled());
    assert!(!harness.get(Role::Button, "Save as playlist…").node.is_disabled());
}

#[test]
fn a_query_that_changes_something_is_never_run_twice() {
    let (client, mut harness) = start_query("library | add Mix", &[("library", "source"), ("add", "action")]);
    harness.click(Role::Button, "Play");
    let lines = until_called(&client, &mut harness, "query -- ");
    assert!(lines.iter().all(|line| line.contains("--explain") || !line.contains("add Mix")), "{lines:?}");
    assert!(lines.iter().any(|line| line.ends_with("| play --background")), "{lines:?}");

    harness.click(Role::Button, "Save as playlist…");
    harness.settle();
    harness.click(Role::TextInput, "Name");
    harness.type_text("Mine");
    harness.click(Role::Button, "Save");
    let lines = until_called(&client, &mut harness, "import");
    assert_eq!(lines[0], "undo --list -- Mine", "how it will be called");
    assert!(lines[1].starts_with("import --replace --playlist=Mine -- "), "{lines:?}");
}

#[test]
fn the_query_reference_leaves_out_what_is_refused() {
    let (_, mut harness) = start();
    open_tool(&mut harness, "Query");
    until(&mut harness, "Every song in the library");
    assert!(!shows(&harness, "browse"));
}

#[test]
fn settings_follow_changes_from_elsewhere() {
    let (client, mut harness) = start();
    let says = |player: &str| {
        answer(&client, "config options", settings::options(&[("play.player", player.into())]));
    };
    let has = |gui: &Gui, player| {
        let options = gui.shared.options.value.as_ref();
        options.and_then(|it| it.get("play.player")).is_some_and(|it| it.value == player)
    };
    says("mpv");
    harness.app.shared.options.reload();
    harness.click(Role::Link, "Settings");
    wait(&mut harness, |gui| has(gui, "mpv"));
    says("vlc");
    let set = entry("c", "terminal", "config set play.player vlc", "Change a setting", "done");
    client.say(json!({"type": "activity", "entry": set}));
    wait(&mut harness, |gui| has(gui, "vlc"));
}

/// The failure from before must not take in the new one: it would stay below the good news.
#[test]
fn a_player_that_was_not_updated_is_named_above_older_messages() {
    let (client, mut harness) = start();
    let players = json!([{"name": "cliamp", "enabled": true}, {"name": "folder", "enabled": false}]);
    answer(&client, "players", players);
    let took = |client: &Fake, ok: bool| {
        answer(client, "players sync", json!({"playlists": 1, "sinks": {"folder": ok, "cliamp": true}}));
    };
    open_tool(&mut harness, "Sync and services");
    harness.click(Role::Tab, "Players");
    until(&mut harness, "folder");
    for ok in [false, true, false] {
        took(&client, ok);
        harness.click(Role::Button, "Update folder");
        until_called(&client, &mut harness, "players sync --only=folder");
    }
    let bottom = |text: &str| {
        let toasts = [Role::Alert, Role::Status].into_iter().flat_map(|role| harness.all(role));
        let shown = toasts.filter(|it| it.name().is_some_and(|name| name.contains(text)));
        shown.map(|it| it.rect().bottom()).fold(0.0, f32::max)
    };
    let failed = bottom("Problems: Update folder");
    assert!(shows(&harness, "Not updated: folder."));
    assert!(failed > bottom("Finished: Update folder"), "the newest is nearest the edge");
    open_tool(&mut harness, "Query");
    harness.settle();
    assert!(!shows(&harness, "Not updated: folder."), "it belongs to the page where it came up");
}

#[test]
fn an_import_without_some_songs_is_not_called_finished() {
    let (client, mut harness) = start();
    let envelope = json!({"ok": false, "data": {"missing": ["Nobody - Not There"]}, "meta": {"warnings": []},
        "error": {"type": "ExitCode", "message": "", "exit_code": 1}});
    client.answers.lock().unwrap().insert(0, ("sync".into(), envelope));
    open_tool(&mut harness, "Sync and services");
    harness.click(Role::Button, "Sync everything");
    until(&mut harness, "Finished with problems: ");
}

#[test]
fn a_login_is_told_in_numbered_steps() {
    let (client, mut harness) = start();
    answer(&client, "auth status", json!([account("ytmusic", "disconnected", Value::Null, Value::Null)]));
    answer(&client, "auth ytmusic --start", json!({"instructions": "for a terminal"}));
    harness.click(Role::Link, "Settings");
    settings::open_group(&mut harness, "Accounts");
    until(&mut harness, "Not connected");
    harness.settle();
    harness.click(Role::Button, "Log in to YouTube Music");
    until(&mut harness, "1. Open the page");
    harness.settle();
    picture(&harness, "login-steps");
    assert!(shows(&harness, "5. Come back") && !shows(&harness, "for a terminal"));
    assert!(harness.find(Role::Button, "Open in the browser").is_some());
}

/// A message gets its place in the frame after the one where it was measured.
#[test]
fn an_error_about_a_login_leads_to_the_accounts() {
    let (client, mut harness) = start();
    answer(&client, "auth status", json!([account("ytmusic", "disconnected", Value::Null, Value::Null)]));
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []}, "error": {"type": "MusicctlError",
        "message": "You are not logged in.", "exit_code": 1, "action": "login_ytmusic"}});
    client.answers.lock().unwrap().insert(0, ("rename".into(), refused));
    harness.app.shared.send(Box::new(|model, ui| model.shared.act(ui, vec!["rename".into()], "Renamed")));
    until(&mut harness, "That did not work");
    harness.settle();
    harness.frame();
    harness.click(Role::Button, "Open Accounts");
    until(&mut harness, "YouTube Music");
    assert!(!shows(&harness, "That did not work"));
}
