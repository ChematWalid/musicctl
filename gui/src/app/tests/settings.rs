//! The settings, which the window draws as `musicctl config options` describes them.

use super::features::{answer, until, until_called};
use super::*;
use crate::state::asked::LibraryAction;

/// What `musicctl config options` says on Linux without a config file, after these `changes` of values.
pub fn options(changes: &[(&str, Value)]) -> Value {
    let mut all: Value = serde_json::from_str(include_str!("options.json")).unwrap();
    for (key, value) in changes {
        setting(&mut all, key)["value"] = value.clone();
    }
    all
}

fn setting<'a>(all: &'a mut Value, key: &str) -> &'a mut Value {
    let settings = all["settings"].as_array_mut().unwrap();
    settings.iter_mut().find(|setting| setting["key"] == key).unwrap()
}

fn settings(client: &Fake, harness: &mut Harness<Gui>) {
    settings_with(client, harness, &[]);
}

/// The settings page with these values, high enough for all of them.
fn settings_with(client: &Fake, harness: &mut Harness<Gui>, changes: &[(&str, Value)]) {
    show(client, harness, options(changes));
}

fn show(client: &Fake, harness: &mut Harness<Gui>, all: Value) {
    answer(client, "config options", all);
    harness.app.shared.options.reload();
    harness.resize(1200, 4000);
    harness.click(Role::Link, "Settings");
    draw_until(harness, "the groups", |harness| harness.find(Role::Link, "Sync settings").is_some());
    harness.settle();
    calls(client);
}

/// Opens the group `name` of the settings. How it is with the counting comes later, and moves what is below it.
pub fn open_group(harness: &mut Harness<Gui>, name: &str) {
    let link = format!("{name} settings");
    draw_until(harness, name, |harness| harness.find(Role::Link, &link).is_some());
    harness.settle();
    harness.click(Role::Link, &link);
    draw_until(harness, name, |harness| is_open(harness, name));
    wait(harness, |gui| !gui.counting.service.loading);
}

pub fn is_open(harness: &Harness<Gui>, name: &str) -> bool {
    let shown = &harness.app.model.settings.shown;
    harness.app.page == Page::Settings && shown.group == name && shown.words.is_empty()
}

/// Adds `setting` in a group "Made up".
fn add(all: &mut Value, setting: Value) {
    let group = json!({"name": "Made up", "sections": [{"title": "New", "items": [setting["key"]]}]});
    all["groups"].as_array_mut().unwrap().push(group);
    all["settings"].as_array_mut().unwrap().push(setting);
}

#[test]
fn each_switch_of_the_sync_writes_its_key_and_what_deletes_asks() {
    let (client, mut harness) = start();
    settings(&client, &mut harness);
    open_group(&mut harness, "Sync");
    for (group, label, key) in [
        ("Sync", "Follow my Liked Songs on Spotify too", "spotify.include_liked"),
        ("Players and devices", "Number the songs in these folders", "sync.playlist_numbering"),
    ] {
        open_group(&mut harness, group);
        harness.click(Role::Switch, label);
        let lines = until_called(&client, &mut harness, "config set");
        assert!(lines.contains(&format!("config set -- {key} true")), "{lines:?}");
    }
    open_group(&mut harness, "Sync");
    for (label, key) in [
        ("Delete songs that are in no playlist", "sync.prune_orphans"),
        ("Delete playlists that were deleted there", "sync.remove_deleted_playlists"),
    ] {
        harness.click(Role::Switch, label);
        harness.settle();
        assert!(calls(&client).iter().all(|line| !line.starts_with("config set")), "{label} asks first");
        harness.click(Role::Button, "Cancel");
        harness.settle();
        harness.click(Role::Switch, label);
        harness.settle();
        harness.click(Role::Button, "Turn on");
        let lines = until_called(&client, &mut harness, "config set");
        assert_eq!(lines[0], format!("config set -- {key} true"));
    }
    open_group(&mut harness, "Players and devices");
    harness.click(Role::ComboBox, "Folders of playlists");
    harness.settle();
    harness.click(Role::ListBoxOption, "None, only playlist files");
    let lines = until_called(&client, &mut harness, "config set");
    assert_eq!(lines[0], "config set -- sync.link_mode \"m3u\"");
}

fn service(enabled: bool, running: bool, elsewhere: bool, ok: Value) -> Value {
    json!({"name": "watch", "enabled": enabled, "own": false, "running": running, "elsewhere": elsewhere,
           "ok": ok})
}

#[test]
fn counting_begins_only_with_a_click() {
    let (client, mut harness) = start();
    answer(&client, "timer status watch", service(false, false, false, Value::Null));
    settings(&client, &mut harness);
    open_group(&mut harness, "Playback");
    until(&mut harness, "Not counting.");
    assert!(calls(&client).iter().all(|line| !line.starts_with("timer")));
    answer(&client, "timer status watch", service(true, true, false, true.into()));
    harness.click(Role::Switch, "Count what I listen to");
    let lines = until_called(&client, &mut harness, "timer enable");
    assert_eq!(lines[0], "timer enable watch");
    until(&mut harness, "Counting now.");
    assert!(!shows(&harness, "The statistics use other plays now."), "all plays are used");
    answer(&client, "timer status watch", service(false, false, false, Value::Null));
    harness.click(Role::Switch, "Count what I listen to");
    assert_eq!(until_called(&client, &mut harness, "timer disable")[0], "timer disable watch");
}

#[test]
fn it_says_when_the_statistics_leave_out_what_is_counted() {
    let (client, mut harness) = start();
    answer(&client, "timer status watch", service(true, true, false, true.into()));
    settings_with(&client, &mut harness, &[("history.source", json!("cliamp"))]);
    open_group(&mut harness, "Playback");
    until(&mut harness, "The statistics use other plays now.");
}

/// It looks again by itself.
#[test]
fn it_says_how_it_is_with_the_counting() {
    let (client, mut harness) = start();
    answer(&client, "timer status watch", service(false, true, true, Value::Null));
    settings(&client, &mut harness);
    open_group(&mut harness, "Playback");
    until(&mut harness, "Counting now.");
    for (now, words) in [
        (service(true, false, false, false.into()), "On, but it does not run."),
        (service(true, false, false, true.into()), "Starting…"),
    ] {
        answer(&client, "timer status watch", now);
        harness.app.counting.service.reload();
        until(&mut harness, words);
    }
    answer(&client, "timer status watch", service(true, true, false, true.into()));
    until(&mut harness, "Counting now.");
}

#[test]
fn a_setting_appears_when_the_one_it_needs_is_on() {
    let (client, mut harness) = start();
    settings(&client, &mut harness);
    open_group(&mut harness, "Players and devices");
    picture(&harness, "settings-players");
    let has_folder = |harness: &Harness<Gui>| harness.find(Role::TextInput, "Folder of cmus").is_some();
    assert!(!has_folder(&harness));
    answer(&client, "config options", options(&[("sinks.cmus.enabled", json!(true))]));
    harness.app.shared.options.reload();
    draw_until(&mut harness, "the folder of cmus", has_folder);
}

/// The settings while VLC is not installed, as the one at `key` says.
fn without_vlc(key: &str) -> Value {
    let mut all = options(&[]);
    let choices = setting(&mut all, key)["choices"].as_array_mut().unwrap();
    let vlc = choices.iter_mut().find(|choice| choice["value"] == "vlc").unwrap();
    (vlc["usable"], vlc["why"]) = (false.into(), "VLC is not installed".into());
    all
}

#[test]
fn a_player_that_is_not_installed_is_taken_out_of_a_list_and_put_back() {
    let (client, mut harness) = start();
    show(&client, &mut harness, without_vlc("watch.players"));
    open_group(&mut harness, "Playback");
    picture(&harness, "players-counted");
    let vlc = "VLC (VLC is not installed)";
    let buttons = harness.all(Role::Button);
    let mut fewer = without_vlc("watch.players");
    setting(&mut fewer, "watch.players")["value"] = json!(["mpv", "cliamp", "audacious"]);
    answer(&client, "config options", fewer);
    let cross = buttons.iter().find(|it| it.node.description() == Some(vlc)).expect("its cross");
    harness.click_at(cross.center());
    let without = "config set -- watch.players [\"mpv\",\"cliamp\",\"audacious\"]";
    assert_eq!(until_called(&client, &mut harness, "config")[0], without);
    draw_until(&mut harness, "the list without it", |harness| {
        !harness.all(Role::Button).iter().any(|it| it.node.description() == Some(vlc))
    });
    wait(&mut harness, |gui| !gui.shared.options.loading && !gui.shared.options.is_new());
    harness.click(Role::ComboBox, "Players whose plays are counted");
    harness.settle();
    harness.click(Role::ListBoxOption, vlc);
    let again = "config set -- watch.players [\"mpv\",\"cliamp\",\"audacious\",\"vlc\"]";
    assert_eq!(until_called(&client, &mut harness, "config")[0], again);
}

#[test]
fn a_choice_that_cannot_be_used_says_why_and_is_not_taken() {
    let (client, mut harness) = start();
    show(&client, &mut harness, without_vlc("play.player"));
    open_group(&mut harness, "Playback");
    picture(&harness, "settings");
    harness.click(Role::ComboBox, "Player");
    harness.settle();
    harness.click(Role::ListBoxOption, "VLC (VLC is not installed)");
    harness.settle();
    assert!(calls(&client).iter().all(|line| !line.starts_with("config")));
}

#[test]
fn a_number_that_is_not_set_can_be_chosen_and_given_back() {
    let (client, mut harness) = start();
    settings(&client, &mut harness);
    open_group(&mut harness, "Downloads");
    harness.click(Role::CheckBox, "Choose it yourself");
    assert_eq!(until_called(&client, &mut harness, "config")[0], "config set -- download.threads 1");
    answer(&client, "config options", options(&[("download.threads", json!(4))]));
    harness.app.shared.options.reload();
    wait(&mut harness, |gui| !gui.shared.options.loading && !gui.shared.options.is_new());
    calls(&client);
    harness.click(Role::CheckBox, "Choose it yourself");
    assert_eq!(until_called(&client, &mut harness, "config")[0], "config unset -- download.threads");
}

#[test]
fn a_place_is_chosen_in_a_dialog() {
    let (client, mut harness) = start();
    settings(&client, &mut harness);
    open_group(&mut harness, "Lyrics and tags");
    harness.click(Role::Button, "Choose Model for writing lyrics down");
    harness.settle();
    harness.app.shared.choose_there(vec!["/models/small.bin".into()]);
    let asked = until_called(&client, &mut harness, "config");
    assert_eq!(asked[0], "config set -- lyrics.whisper_model \"/models/small.bin\"");
}

#[test]
fn what_a_text_speaks_of_is_a_button_beside_it() {
    let (client, mut harness) = start();
    settings(&client, &mut harness);
    open_group(&mut harness, "Sync");
    harness.click(Role::Button, "Show what a sync would change: Delete songs that are in no playlist");
    let asked = until_called(&client, &mut harness, "--dry-run");
    assert_eq!(asked[0], "--dry-run sync --prune-orphans");
    answer(&client, "undo", json!({"playlist": "Gone", "tracks": 3}));
    harness
        .click(Role::Button, "Undo the last change of a playlist: Delete playlists that were deleted there");
    until(&mut harness, "Undid the last change of Gone");
    open_group(&mut harness, "Library");
    harness.click(Role::Button, "Move the library…: Folder of the songs");
    draw_until(&mut harness, "the folders", |harness| {
        harness.app.model.settings.shown.sought.as_ref().is_some_and(|it| it.item == "folders" && it.is_seen)
    });
}

#[test]
fn a_value_that_musicctl_does_not_describe_is_shown() {
    let (client, mut harness) = start();
    let config =
        json!({"mine": {"colour": "blue"}, "smart": {"Rap": {"limit": 9}}, "play": {"player": "mpv"}});
    answer(&client, "config show", config);
    settings(&client, &mut harness);
    open_group(&mut harness, "Plugins");
    draw_until(&mut harness, "the other values", |harness| !harness.all(Role::Term).is_empty());
    let names =
        |role| harness.all(role).iter().filter_map(|it| it.name().map(str::to_owned)).collect::<Vec<_>>();
    assert_eq!(names(Role::Term), ["mine.colour"]);
}

#[test]
fn a_playlist_is_exported_in_a_format_of_musicctl() {
    let (client, mut harness) = start();
    harness.app.shared.send(Box::new(|model, ui| model.on_library(ui, LibraryAction::ExportAll)));
    until(&mut harness, "Export all playlists");
    harness.settle();
    picture(&harness, "export");
    harness.click(Role::ComboBox, "Format");
    harness.settle();
    harness.click(Role::ListBoxOption, "JSPF (ListenBrainz)");
    harness.settle();
    harness.click(Role::Button, "Choose where…");
    harness.settle();
    harness.app.shared.choose_there(vec!["/tmp/lists".into()]);
    let asked = until_called(&client, &mut harness, "export");
    assert_eq!(asked[0], "export --all --format=jspf --output=/tmp/lists/");
}

#[test]
fn counting_that_does_not_run_is_started_again_here() {
    let (client, mut harness) = start();
    answer(&client, "timer status watch", service(true, false, false, false.into()));
    settings(&client, &mut harness);
    open_group(&mut harness, "Playback");
    until(&mut harness, "On, but it does not run.");
    harness.settle();
    harness.click(Role::Button, "Start it again");
    assert_eq!(until_called(&client, &mut harness, "timer")[0], "timer enable watch");
}

/// The page with one more setting, of which the choice "delete" destroys something.
fn show_dangerous(client: &Fake, harness: &mut Harness<Gui>, kind: &str, value: &Value) {
    let choice = |name: &str, danger: &str| json!({"value": name, "label": name.to_uppercase(), "usable": true, "here": true, "danger": danger});
    let mut all = options(&[]);
    add(
        &mut all,
        json!({
        "key": "made.up", "type": kind, "label": "Old songs", "value": value,
        "choices": [choice("keep", ""), choice("delete", "They are gone for good.")]}),
    );
    show(client, harness, all);
    open_group(harness, "Made up");
}

/// The page with one more setting, which takes other values than its choices too.
pub fn show_choice(client: &Fake, harness: &mut Harness<Gui>) {
    let mut all = options(&[]);
    add(
        &mut all,
        json!({
        "key": "made.up", "type": "choice", "label": "Old songs", "value": "keep",
        "others": true, "choices": [{"value": "keep", "label": "KEEP", "usable": true, "here": true}]}),
    );
    show(client, harness, all);
    open_group(harness, "Made up");
}

fn sets(client: &Fake) -> Vec<String> {
    calls(client).into_iter().filter(|line| line.starts_with("config set")).collect()
}

#[test]
fn a_choice_that_destroys_something_asks_first() {
    let (client, mut harness) = start();
    show_dangerous(&client, &mut harness, "choice", &json!("keep"));
    let choose = |harness: &mut Harness<Gui>| {
        harness.click(Role::ComboBox, "Old songs");
        harness.settle();
        harness.click(Role::ListBoxOption, "DELETE");
        harness.settle();
    };
    choose(&mut harness);
    picture(&harness, "danger");
    let question = harness.app.shared.questions.question.as_ref().unwrap();
    assert_eq!(
        (question.title.as_str(), question.text.as_str()),
        ("Old songs: DELETE?", "They are gone for good.")
    );
    harness.click(Role::Button, "Cancel");
    harness.settle();
    assert!(sets(&client).is_empty());
    assert_eq!(harness.get(Role::ComboBox, "Old songs").node.value(), Some("KEEP"), "as it was");
    choose(&mut harness);
    harness.click(Role::Button, "Save");
    assert_eq!(until_called(&client, &mut harness, "config")[0], "config set -- made.up \"delete\"");
}

#[test]
fn a_list_asks_only_about_what_is_new_in_it() {
    let (client, mut harness) = start();
    show_dangerous(&client, &mut harness, "lines", &json!(["keep"]));
    harness.click(Role::ComboBox, "Old songs");
    harness.settle();
    harness.click(Role::ListBoxOption, "DELETE");
    harness.settle();
    assert!(sets(&client).is_empty(), "it asks first");
    harness.click(Role::Button, "Save");
    assert_eq!(
        until_called(&client, &mut harness, "config")[0],
        "config set -- made.up [\"keep\",\"delete\"]"
    );
}

#[test]
fn what_a_newer_musicctl_adds_is_shown_as_far_as_it_is_known() {
    let (client, mut harness) = start();
    let mut all = options(&[]);
    let known = setting(&mut all, "sync.playlist_numbering");
    (known["action"], known["colour"]) = ("earlier_days".into(), json!({"new": [1]}));
    add(
        &mut all,
        json!({
        "key": "made.up", "type": "map", "label": "A new kind", "value": {"a": 1}}),
    );
    all["news"] = json!([1, 2]);
    show(&client, &mut harness, all);
    open_group(&mut harness, "Made up");
    assert!(shows(&harness, r#"{"a":1}"#), "its value");
    open_group(&mut harness, "Players and devices");
    let buttons = harness.all(Role::Button);
    assert!(
        !buttons
            .iter()
            .any(|it| it.name().is_some_and(|name| name.ends_with("Number the songs in these folders")))
    );
    harness.click(Role::Switch, "Number the songs in these folders");
    assert_eq!(
        until_called(&client, &mut harness, "config")[0],
        "config set -- sync.playlist_numbering true"
    );
}

#[test]
fn letting_the_songs_of_a_day_go_asks_first() {
    let (client, mut harness) = start();
    settings(&client, &mut harness);
    open_group(&mut harness, "Recommendations");
    let after = "Songs of a day when its playlist goes";
    assert!(harness.find(Role::ComboBox, "Never delete").is_none(), "it is about deleting");
    harness.click(Role::ComboBox, after);
    harness.settle();
    let delete = harness.all(Role::ListBoxOption).last().unwrap().name().unwrap().to_owned();
    harness.click(Role::ListBoxOption, &delete);
    harness.settle();
    picture(&harness, "daily-after");
    assert!(sets(&client).is_empty());
    harness.click(Role::Button, "Save");
    assert_eq!(
        until_called(&client, &mut harness, "config")[0],
        "config set -- recommend.daily_after \"delete\""
    );
}

#[test]
fn a_setting_of_a_service_leads_to_the_logins() {
    for label in ["YouTube Music playlists to follow", "Follow my Liked Songs on Spotify too"] {
        let (client, mut harness) = start();
        answer(&client, "auth status", json!([]));
        settings(&client, &mut harness);
        open_group(&mut harness, "Sync");
        harness.click(Role::Button, &format!("Open Accounts: {label}"));
        draw_until(&mut harness, "the accounts", |harness| is_open(harness, "Accounts"));
    }
}

#[test]
fn a_bit_rate_is_chosen_where_the_format_has_one() {
    let (client, mut harness) = start();
    settings(&client, &mut harness);
    open_group(&mut harness, "Downloads");
    harness.click(Role::ComboBox, "Quality");
    harness.settle();
    harness.click(Role::ListBoxOption, "192k");
    assert_eq!(until_called(&client, &mut harness, "config")[0], "config set -- download.bitrate \"192k\"");
    answer(&client, "config options", options(&[("download.format", json!("flac"))]));
    harness.app.shared.options.reload();
    wait(&mut harness, |gui| !gui.shared.options.loading && !gui.shared.options.is_new());
    assert!(harness.find(Role::ComboBox, "Quality").is_none());
}

#[test]
fn letting_songs_go_offers_to_include_the_days_that_are_there() {
    let (client, mut harness) = start();
    let day = json!({"name": "Monday Recommendation", "weekday": "Monday", "made_on": "2026-12-07"});
    answer(&client, "recommend days", json!({"mode": "auto", "days": [day]}));
    let done = json!({"included": [], "unknown": ["Monday Recommendation"]});
    answer(&client, "recommend days --include-earlier", done);
    harness.app.daily.reload();
    settings(&client, &mut harness);
    draw_until(&mut harness, "the days", |harness| harness.app.daily.day("Monday Recommendation").is_some());
    let set = setting(&mut options(&[]), "recommend.daily_after").clone();
    let set: crate::state::options::Setting = serde_json::from_value(set).unwrap();
    harness.app.shared.send(Box::new(move |model, ui| model.shared.save_setting(ui, &set, &"delete".into())));
    let title =
        |harness: &Harness<Gui>| harness.app.shared.questions.question.as_ref().map(|it| it.title.clone());
    draw_until(&mut harness, "the question", |harness| title(harness).is_some());
    harness.click(Role::Button, "Save");
    draw_until(&mut harness, "the offer", |harness| {
        title(harness).is_some_and(|title| title == "Include the days that are there?")
    });
    harness.settle();
    harness.click(Role::Button, "Include");
    until(&mut harness, "No day was included");
    assert_eq!(sets(&client), ["config set -- recommend.daily_after \"delete\""]);
    assert!(shows(&harness, "their songs stay: Monday Recommendation"));
}

#[test]
fn counting_is_turned_on_beside_the_setting_that_needs_it() {
    let (client, mut harness) = start();
    let mut all = options(&[("recommend.daily_after", json!("delete"))]);
    setting(&mut all, "recommend.daily_spare")["action"] = "count_plays".into();
    show(&client, &mut harness, all);
    open_group(&mut harness, "Recommendations");
    assert!(
        harness
            .find(Role::Button, "Include the days that are there: Songs of a day when its playlist goes")
            .is_some()
    );
    harness.click(Role::Button, "Count what I listen to: Never delete");
    assert_eq!(until_called(&client, &mut harness, "timer enable")[0], "timer enable watch");
}
