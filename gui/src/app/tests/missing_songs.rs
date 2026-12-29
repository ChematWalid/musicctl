//! A run that made what was asked for, except for some songs.

use super::features::{answer, recent, until, until_called};
use super::*;

const SONGS: [&str; 4] = ["Mira - Bahr", "Juno Reed - Harbour", "Nell Quist - Low Tide", "Arvo Hale - Ember"];

fn rows(songs: &[&str]) -> Value {
    let row = |song: &&str| {
        json!({"song": song, "why": "Video unavailable", "playlist": "Monday Recommendation",
                                   "choices": [{"title": format!("{song} (Live)"), "url": "https://youtu.be/aaaaaaaaaaa"}]})
    };
    songs.iter().map(row).collect()
}

fn warnings(songs: &[&str]) -> Vec<String> {
    let line =
        |song: &&str| format!("Failed to download '{song}': Video unavailable. Another result can be added.");
    songs.iter().map(line).collect()
}

/// Runs a job that answers this, on the page Activity.
fn ran(code: i32, data: Value, warnings: &[String]) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    let error = json!({"type": "ExitCode", "message": "", "exit_code": code});
    let envelope = json!({"ok": code == 0, "data": data, "error": if code == 0 { Value::Null } else { error },
                          "meta": {"warnings": warnings}});
    client.answers.lock().unwrap().insert(0, ("recommend --daily".into(), envelope));
    harness.app.page = Page::Activity;
    let args = vec!["recommend".into(), "--daily".into()];
    harness.app.shared.send(Box::new(|model, ui| model.shared.run(ui, "Make today's playlist", args)));
    wait(&mut harness, |gui| gui.shared.jobs.all().first().is_some_and(|job| job.result.is_some()));
    harness.settle();
    (client, harness)
}

/// The log knows the run too, with this `state` and `summary`.
fn log(client: &Fake, harness: &mut Harness<Gui>, state: &str, summary: Value) {
    let mut entry = recent("1", 0.0, "recommend --daily", "Make today's playlist", Value::Null);
    (entry["origin"], entry["state"], entry["summary"]) = ("gui".into(), state.into(), summary);
    answer(client, "activity", json!([entry]));
    harness.app.shared.activity.reload();
    draw_until(harness, "both in one", |harness| harness.app.shared.runs()[0].entry.is_some());
    harness.settle();
}

fn times(harness: &Harness<Gui>, text: &str) -> usize {
    [Role::Label, Role::Alert, Role::Status, Role::Button]
        .into_iter()
        .flat_map(|role| harness.all(role))
        .filter(|it| it.name().is_some_and(|name| name.contains(text)))
        .count()
}

#[test]
fn songs_that_are_missing_are_one_line_with_a_way_to_them() {
    let data = json!({"downloaded": 16, "failed": 4, "not_downloaded": rows(&SONGS)});
    let (client, mut harness) = ran(1, data, &warnings(&SONGS));
    log(&client, &mut harness, "failed", Value::Null);
    picture(&harness, "missing-run");
    assert_eq!(times(&harness, "4 songs could not be downloaded"), 1);
    assert_eq!(times(&harness, "Failed to download"), 0, "the list says it");
    assert!(shows(&harness, "Finished") && !shows(&harness, "with problems"));
    harness.click(Role::RadioButton, "Failed");
    harness.settle();
    assert!(!shows(&harness, "Make today's playlist"));
    harness.click(Role::RadioButton, "All");
    harness.settle();
    calls(&client);
    harness.get(Role::Button, "Add Nell Quist - Low Tide (Live)");
    harness.click(Role::Button, "Add Mira - Bahr (Live)");
    let asked = until_called(&client, &mut harness, "add");
    assert_eq!(asked, ["add --playlist=Monday Recommendation -- https://youtu.be/aaaaaaaaaaa"]);
}

#[test]
fn a_run_that_got_none_of_its_songs_has_failed() {
    let data = json!({"downloaded": 0, "failed": 4, "not_downloaded": rows(&SONGS)});
    let (client, mut harness) = ran(1, data, &warnings(&SONGS));
    let mut entry = recent("1", 0.0, "recommend --daily", "Make today's playlist", Value::Null);
    (entry["origin"], entry["state"], entry["missing"]) = ("gui".into(), "failed".into(), 4.into());
    answer(&client, "activity", json!([entry]));
    harness.app.shared.activity.reload();
    draw_until(&mut harness, "both in one", |harness| harness.app.shared.runs()[0].entry.is_some());
    harness.settle();
    assert!(shows(&harness, "Finished with problems"));
    harness.click(Role::RadioButton, "Failed");
    harness.settle();
    assert!(shows(&harness, "Make today's playlist"));
}

#[test]
fn the_summary_of_the_log_is_the_line_when_it_says_how_many() {
    let data = json!({"downloaded": 17, "failed": 3, "not_downloaded": rows(&SONGS[..3])});
    let (client, mut harness) = ran(0, data, &warnings(&SONGS[..3]));
    let said = "Monday Recommendation: 17 songs, 3 could not be downloaded.";
    log(&client, &mut harness, "done", said.into());
    until(&mut harness, said);
    harness.settle();
    assert_eq!(times(&harness, "could not be downloaded"), 1);
    harness.get(Role::Button, "Add Mira - Bahr (Live)");
}

#[test]
fn warnings_of_a_finished_run_are_quiet() {
    let few = ["One is odd.".to_owned(), "Two is odd.".to_owned()];
    let (_client, harness) = ran(0, json!({"downloaded": 20}), &few);
    assert_eq!((times(&harness, "One is odd."), harness.all(Role::Alert).len()), (1, 0));
    assert!(!shows(&harness, "with problems"));
    let many: Vec<_> = (0..3).map(|i| format!("Number {i} is odd.")).collect();
    let (_client, mut harness) = ran(0, json!({"downloaded": 20}), &many);
    assert_eq!(times(&harness, "is odd."), 0, "folded");
    harness.click(Role::Button, "Details (3)");
    harness.settle();
    assert_eq!((times(&harness, "is odd."), harness.all(Role::Alert).len()), (3, 0));
}

#[test]
fn a_run_that_failed_is_red_as_before() {
    let (client, mut harness) = start();
    let failed = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "MusicctlError", "message": "No connection.", "exit_code": 1}});
    client.answers.lock().unwrap().insert(0, ("recommend --daily".into(), failed));
    harness.app.page = Page::Activity;
    let args = vec!["recommend".into(), "--daily".into()];
    harness.app.shared.send(Box::new(|model, ui| model.shared.run(ui, "Make today's playlist", args)));
    until(&mut harness, "No connection.");
    assert_eq!(harness.all(Role::Alert).len(), 1, "a red box");
    assert!(shows(&harness, "Failed"));
}

#[test]
fn what_a_timer_missed_is_a_quiet_line_too() {
    let (client, mut harness) = start();
    let mut sync = recent("1", 1.0, "sync", "Sync everything", Value::Null);
    sync["missing"] = 3.into();
    let mut pull = recent("2", 2.0, "pull ytmusic", "Merge edits", Value::Null);
    pull["missing"] = 1.into();
    answer(&client, "activity", json!([sync, pull]));
    answer(&client, "doctor", json!({"findings": []}));
    harness.app.shared.activity.reload();
    harness.app.page = Page::Activity;
    until(&mut harness, "3 songs could not be downloaded");
    harness.settle();
    assert!(shows(&harness, "1 song could not be downloaded") && !shows(&harness, "with problems"));
    assert!(harness.find(Role::Button, "Show the songs: Merge edits").is_none(), "nobody knows which");
    harness.click(Role::Button, "Show the songs: Sync everything");
    draw_until(&mut harness, "the problems", |harness| harness.app.page == Page::Upkeep);
}

/// Runs a push with this `error`, which the log of the job had too.
fn pushed(error: &str, data: Value) -> Harness<Gui> {
    let (client, mut harness) = start();
    let envelope = json!({"ok": false, "data": data, "meta": {"warnings": [error]},
                          "error": {"type": "ExitCode", "message": error, "exit_code": 1}});
    client.answers.lock().unwrap().insert(0, ("push".into(), envelope));
    harness.app.page = Page::Activity;
    let args = vec!["push".into(), "ytmusic".into(), "--all".into()];
    harness.app.shared.send(Box::new(|model, ui| model.shared.run(ui, "Push to YouTube Music", args)));
    wait(&mut harness, |gui| gui.shared.jobs.all().first().is_some_and(|job| job.result.is_some()));
    for (level, message) in [("warning", error), ("info", "2 songs compared")] {
        client.say(json!({"type": "log", "job": 1, "level": level, "message": message}));
    }
    wait(&mut harness, |gui| gui.shared.jobs.all()[0].log.len() == 2);
    harness.settle();
    harness
}

#[test]
fn a_problem_is_told_once_and_its_results_have_names() {
    let why = "YouTube Music has no match for 1 song, so it was left out:\nMira - Bahr (in Mix)";
    let results = json!({"results": [{"playlist": "Evening walk", "pushed": 2}]});
    let mut harness = pushed(why, results);
    picture(&harness, "push-problem");
    assert_eq!(times(&harness, "no match for 1 song"), 1);
    harness.click(Role::Button, "Log (1)");
    harness.settle();
    assert_eq!(times(&harness, "no match for 1 song"), 1, "the log does not repeat it");
    assert!(shows(&harness, "2 songs compared") && !shows(&harness, "info: "));
    assert!(harness.all(Role::Term).is_empty());
    harness.click(Role::Button, "Evening walk");
    harness.settle();
    assert_eq!(harness.all(Role::Term).len(), 2);
    picture(&harness, "push-problem-open");
}
