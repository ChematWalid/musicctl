//! A run is one entry, whatever its command line looks like, and can be done again.

use super::features::{answer, recent, until, until_called};
use super::*;
use crate::state::activity::RunState;

const ODD: &str = "ميرا - It's \"C:\\new\" %PATH% 'x'";

/// What the log has of the last job, as Windows and Linux write its command.
fn logged(client: &Fake, harness: &mut Harness<Gui>, command: &str, args: &[&str], error: Value) {
    let number = harness.app.shared.jobs.all()[0].number;
    let mut entry = recent(&number.to_string(), 0.0, command, "What the log calls it", error);
    (entry["origin"], entry["args"]) = ("gui".into(), json!(args));
    client.say(json!({"type": "activity", "entry": entry}));
    draw_until(harness, "the entry", |harness| {
        harness.app.shared.runs().iter().any(|run| run.entry.is_some())
    });
    harness.settle();
}

fn refuse(client: &Fake, line: &str, kind: &str, why: &str, action: &str) {
    let envelope = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": kind, "message": why, "exit_code": 1, "action": action}});
    client.answers.lock().unwrap().insert(0, (line.into(), envelope));
}

#[test]
fn a_run_with_odd_words_is_one_entry_on_both_systems_and_is_done_again() {
    for command in [
        r#"add --playlist=Mix -- 'ميرا - It'"'"'s "C:\new" %PATH% '"'"'x'"'"''"#,
        r#"add --playlist=Mix -- "ميرا - It's \"C:\new\" %PATH% 'x'""#,
    ] {
        let (client, mut harness) = start();
        refuse(&client, "add", "RuntimeError", "Video unavailable", "");
        harness.app.shared.send(Box::new(|model, ui| {
            model.shared.add_song(ui, ODD, "Mix");
        }));
        until_called(&client, &mut harness, "add");
        assert_eq!(client.titles.lock().unwrap().as_slice(), [format!("Add {ODD}")], "the log gets it too");
        logged(
            &client,
            &mut harness,
            command,
            &["add", "--playlist=Mix", "--", ODD],
            "Video unavailable".into(),
        );
        assert_eq!(harness.app.shared.runs().len(), 1, "{command}");
        harness.app.page = Page::Activity;
        until(&mut harness, "Failed");
        harness.settle();
        harness.click(Role::Button, &format!("Try again: Add {ODD}"));
        let again = until_called(&client, &mut harness, "add");
        assert_eq!(again, [format!("add --playlist=Mix -- {ODD}")]);
    }
}

/// The list is still there, and what is missing is noted as the first time.
/// The window is high enough for all runs, as each new one moves the button down.
#[test]
fn a_list_that_failed_is_done_again_and_one_that_worked_leaves_nothing_behind() {
    let (client, mut harness) = start();
    harness.resize(1200, 2000);
    let song = json!({"song": "Mira - Bahr", "why": "No result is it.", "choices": []});
    let partly = json!({"ok": false, "data": {"failed": [song]}, "meta": {"warnings": ["No."]},
        "error": {"type": "ExitCode", "message": "", "exit_code": 1}});
    client.answers.lock().unwrap().insert(0, ("batch".into(), partly));
    harness.app.shared.send(Box::new(|model, ui| {
        let songs = json!([{"url": "https://x/y", "artist": "Mira", "title": "Bahr"}]);
        let title = "Download songs into Mix".into();
        model.shared.download_songs(ui, &songs, "Mix", title, |_| {});
    }));
    let line = until_called(&client, &mut harness, "batch").remove(0);
    let file = std::path::PathBuf::from(line.rsplit(' ').next().unwrap());
    assert!(std::fs::read_to_string(&file).unwrap().contains("https://x/y"));
    logged(&client, &mut harness, &line, &line.split(' ').collect::<Vec<_>>(), "1 failed".into());
    harness.app.shared.refusals.list.clear();
    harness.app.page = Page::Activity;
    until(&mut harness, "Try again");
    harness.settle();
    harness.click(Role::Button, "Try again: Download songs into Mix");
    assert_eq!(until_called(&client, &mut harness, "batch"), [line]);
    assert_eq!(harness.app.shared.refusals.list[0].playlist, "Mix");
    let rest = json!({"ok": false, "data": {"failed": [], "left": [{"url": "https://x/z", "playlist": "Mix"}]},
        "error": {"type": "ExitCode", "message": "", "exit_code": 1}, "meta": {"warnings": ["1 song left."]}});
    client.answers.lock().unwrap().insert(0, ("batch".into(), rest));
    harness.click(Role::Button, "Try again: Download songs into Mix");
    until_called(&client, &mut harness, "batch");
    let kept = std::fs::read_to_string(&file).unwrap();
    assert!(kept.contains("https://x/z") && !kept.contains("https://x/y"), "only the rest");
    answer(&client, "batch", json!({"failed": []}));
    harness.click(Role::Button, "Try again: Download songs into Mix");
    until_called(&client, &mut harness, "batch");
    assert!(!file.exists(), "all of it is done");
    assert!(harness.find(Role::Button, "Try again: Download songs into Mix").is_none());

    harness.app.shared.send(Box::new(|model, ui| {
        model.shared.download_songs(ui, &json!([]), "Mix", "Download songs into Mix".into(), |_| {});
    }));
    let line = until_called(&client, &mut harness, "batch").remove(0);
    assert!(!std::path::Path::new(line.rsplit(' ').next().unwrap()).exists());
}

/// What `batch` answers when YouTube refused the song `Second`, and with what is wrong with `failed`.
fn refuses(client: &Fake, failed: Value) {
    let row = json!({"query": "https://x/Second", "artist": "New", "title": "Second", "playlists": ["Mix"],
        "position": "end"});
    let why = "1 song left. YouTube refuses downloads from this computer for now.";
    let answer = json!({"ok": false, "data": {"processed": 1, "failed": failed, "left": [row]},
        "error": {"type": "ExitCode", "message": "", "exit_code": 1},
        "meta": {"warnings": [why], "actions": ["edit_settings"]}});
    client.answers.lock().unwrap().insert(0, ("batch".into(), answer));
}

/// From “Add all to…” to the last song, though YouTube refused one: nothing is chosen or typed twice.
#[test]
fn from_a_refused_download_to_the_rest() {
    let (client, mut harness) = suggestions::discover();
    harness.resize(1200, 1600);
    refuses(&client, json!([]));
    harness.click(Role::Button, "Add all to…");
    harness.click(Role::MenuItem, "Mix");
    let line = until_called(&client, &mut harness, "batch").remove(0);
    until(&mut harness, "1 song left.");
    harness.settle();
    picture(&harness, "refused-for-now");
    assert!(!shows(&harness, "Not found"), "nothing is wrong with the song");
    logged(&client, &mut harness, &line, &line.split(' ').collect::<Vec<_>>(), "1 song left.".into());

    harness.click(Role::Button, "Details");
    harness.settle();
    assert_eq!(harness.app.page, Page::Activity);
    picture(&harness, "refused-for-now-activity");
    harness.click(Role::Button, "Open Settings");
    harness.settle();
    assert_eq!(harness.app.page, Page::Settings, "where a login for YouTube is chosen");
    open_tool(&mut harness, "Activity");
    harness.settle();

    let file = std::path::PathBuf::from(line.rsplit(' ').next().unwrap());
    let rest = std::fs::read_to_string(&file).unwrap();
    assert!(rest.contains("Second") && !rest.contains("First"), "{rest}");
    answer(&client, "batch", json!({"processed": 1, "failed": [], "left": []}));
    harness.click(Role::Button, "Try again: Download songs into Mix");
    assert_eq!(until_called(&client, &mut harness, "batch"), [line]);
    assert!(!file.exists() && harness.find(Role::Button, "Try again: Download songs into Mix").is_none());
}

#[test]
fn a_song_without_a_result_does_not_hide_those_that_are_left() {
    let (client, mut harness) = suggestions::discover();
    refuses(
        &client,
        json!([{"song": "New - First", "why": "No result is it.", "choices": [], "later": false}]),
    );
    harness.click(Role::Button, "Add all to…");
    harness.click(Role::MenuItem, "Mix");
    until(&mut harness, "Not found: New - First");
    until(&mut harness, "YouTube refuses for now: 1 song left");
}

/// An import has them among those that failed.
#[test]
fn an_import_does_not_call_a_refused_song_not_found() {
    let (client, mut harness) = start();
    let song = json!({"song": "New - First", "why": "YouTube refuses.", "choices": [], "later": true});
    let answer = json!({"ok": false, "data": {"imports": [{"playlist": "Mix", "failed": [song]}]},
        "error": {"type": "ExitCode", "message": "", "exit_code": 1},
        "meta": {"warnings": ["1 song left."], "actions": ["edit_settings"]}});
    client.answers.lock().unwrap().insert(0, ("import".into(), answer));
    let args = vec!["import".into(), "--".into(), "/x/Mix.m3u".into()];
    harness.app.shared.send(Box::new(|model, ui| model.shared.run(ui, "Import playlists", args)));
    until(&mut harness, "1 song left.");
    assert!(!shows(&harness, "Not found") && harness.app.shared.refusals.list.is_empty());
}

#[test]
fn what_is_normal_at_the_start_is_a_hint_with_a_way_on_and_no_failure() {
    let (client, mut harness) = start();
    let why = "There is nothing to start from yet: play some songs.";
    refuse(&client, "recommend", "NothingYetError", why, "add_songs");
    harness.app.page = Page::Activity;
    let args = vec!["recommend".into(), "--daily".into()];
    harness.app.shared.send(Box::new(|model, ui| model.shared.run(ui, "Make today's playlist", args)));
    until(&mut harness, why);
    harness.settle();
    picture(&harness, "nothing-yet");
    assert!(harness.all(Role::Alert).is_empty(), "nothing is red");
    let run = &harness.app.shared.runs()[0];
    assert_eq!((run.state(), run.has_problems()), (RunState::Done, false));
    harness.click(Role::Button, "Add songs from a folder");
    harness.settle();
    assert_eq!(harness.app.page, Page::Settings);

    harness.click(Role::Link, "Discover");
    harness.settle();
    harness.click(Role::Button, "Find more");
    until(&mut harness, why);
    harness.settle();
    picture(&harness, "nothing-yet-discover");
    assert!(!harness.all(Role::Alert).iter().any(|it| it.name().is_some_and(|name| name.contains(why))));
}

/// The guide is for the first start; who comes from a job goes back to it.
#[test]
fn a_job_without_a_program_leads_to_the_programs_and_back() {
    let (client, mut harness) = start();
    answer(&client, "setup", setup::state(3));
    let run = |i: i32, error: Value, action: &str| {
        let mut entry = recent(&i.to_string(), 0.1, &format!("sync {i}"), &format!("Run {i}"), error);
        entry["action"] = action.into();
        entry
    };
    let mut runs: Vec<_> = (0..40).map(|i| run(i, Value::Null, "")).collect();
    runs[20] = run(20, "FFmpeg is missing".into(), "install_programs");
    answer(&client, "activity", json!(runs));
    harness.app.shared.activity.reload();
    harness.app.page = Page::Activity;
    until(&mut harness, "Run 20");
    harness.settle();
    let y = harness.get(Role::Button, "Show the programs").rect().y;
    harness.scroll_at((700.0, 500.0), 0.0, y - 400.0);
    harness.settle();
    let place = harness.app.shared.here.scrolled;
    harness.click(Role::Button, "Show the programs");
    until(&mut harness, "FFmpeg: missing");
    harness.settle();
    picture(&harness, "programs");
    assert_eq!(harness.app.page, Page::Programs);
    assert!(!shows(&harness, "Step 4 of 8") && harness.find(Role::Button, "Install or copy").is_none());
    harness.click(Role::Button, "Back");
    harness.settle();
    assert_eq!((harness.app.page, harness.app.shared.here.scrolled), (Page::Activity, place));
    assert_eq!(harness.app.model.setup.step, 0, "the guide did not move");
}
