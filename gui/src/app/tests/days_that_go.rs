//! What becomes of the playlist of a day: when its songs go, saving it, and bringing them back.

use super::daily::{day, days, discover, say};
use super::features::{answer, until, until_called};
use super::*;

const TUESDAY: &str = "Tuesday Recommendation";
const MONDAY: &str = "Monday Recommendation";

/// Today's and yesterday's, whose songs go.
fn going(mode: &str) -> Value {
    let list = json!([day("Tuesday", "2026-12-08", true), day("Monday", "2026-12-07", false)]);
    let mut known = days(list, mode, Value::Null);
    known["goes_on"] = json!({TUESDAY: "2026-12-15", MONDAY: "2026-12-14"});
    known
}

#[test]
fn a_day_says_when_its_songs_go() {
    let (client, mut harness) = discover(going("auto"));
    assert!(shows(&harness, "Based on One, which you play most · Goes on Tuesday 15 December"));
    picture(&harness, "day-card");
    say(&client, &mut harness, going("ask"));
    harness.settle();
    assert!(shows(&harness, "Goes when newer ones are made"), "nobody makes one each day");
    say(&client, &mut harness, days(json!([day("Tuesday", "2026-12-08", true)]), "auto", Value::Null));
    harness.settle();
    assert!(!shows(&harness, "Goes "), "they stay");
}

#[test]
fn a_day_is_saved_under_a_name_from_its_card_and_can_be_undone() {
    let (client, mut harness) = discover(going("auto"));
    answer(&client, "recommend keep", json!({"from": TUESDAY, "playlist": "Calm", "tracks": 20}));
    harness.click(Role::Button, "Save Today's playlist · 20 songs");
    harness.settle();
    assert_eq!(harness.app.shared.questions.prompt.as_ref().unwrap().value, "Recommendations 2026-12-08");
    harness.app.shared.questions.prompt.as_mut().unwrap().value = "Calm".into();
    harness.frame();
    harness.click(Role::Button, "Save");
    let lines = until_called(&client, &mut harness, "recommend keep");
    assert_eq!(lines[0], "recommend keep --as=Calm -- Tuesday Recommendation");
    until(&mut harness, "Saved as Calm");
    harness.settle();
    harness.frame();
    harness.click(Role::Button, "Undo");
    assert_eq!(until_called(&client, &mut harness, "undo")[0], "undo -- Calm");
}

#[test]
fn the_page_of_a_day_saves_it_and_follows_its_new_name() {
    let (client, mut harness) = discover(going("auto"));
    answer(&client, "recommend keep", json!({"from": TUESDAY, "playlist": "Calm", "tracks": 20}));
    answer(&client, "list", json!([{"name": TUESDAY, "tracks": 20}, {"name": "Calm", "tracks": 20}]));
    harness.app.shared.stale = true;
    harness.app.shared.send(Box::new(|model, ui| model.open(ui, Source::Playlist(TUESDAY.into()))));
    until(&mut harness, "Goes on Tuesday 15 December");
    harness.settle();
    picture(&harness, "day-page");
    harness.click(Role::Button, "Save");
    harness.settle();
    let dialog = harness.app.shared.questions.prompt.take().unwrap();
    harness.app.shared.send(Box::new(|model, ui| (dialog.run)(model, ui, "Calm".into())));
    draw_until(&mut harness, "the saved one", |harness| {
        harness.app.browse.source == Source::Playlist("Calm".into())
    });
}

#[test]
fn a_day_without_a_playlist_is_not_called_missing() {
    let mut known = days(json!([]), "auto", Value::Null);
    known["due"] = false.into();
    let (client, mut harness) = discover(known.clone());
    assert!(shows(&harness, "No playlist today"));
    known["saved"] = true.into();
    say(&client, &mut harness, known);
    harness.settle();
    assert!(shows(&harness, "Today's playlist is saved"));
    assert!(calls(&client).is_empty(), "nothing is downloaded");
}

const BATCH: &str = "20261221T070000000000Z";

/// The page Activity, with a run whose songs are in this `state`.
fn went(state: &str) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    tell(&client, state);
    harness.app.shared.activity.reload();
    harness.app.page = Page::Activity;
    until(&mut harness, "2 songs went with Monday Recommendation");
    harness.settle();
    (client, harness)
}

fn tell(client: &Fake, state: &str) {
    let at = format!("{}T00:05:00+00:00", cpui::Date::today());
    let removed = json!([{"playlist": MONDAY, "songs": ["a.mp3", "b.mp3"], "batch": BATCH, "state": state}]);
    let run = json!([{"id": "1", "at": at, "origin": "timer", "command": "recommend --daily", "state": "done",
                      "title": "Make the daily recommendations", "removed": removed}]);
    answer(client, "activity", run);
}

const BACK: &str = "Bring back the songs of Monday Recommendation";

#[test]
fn bring_back_asks_for_exactly_these_songs_and_only_once() {
    let (client, mut harness) = went("trash");
    picture(&harness, "songs-went");
    answer(&client, "list", json!([{"name": "Recommendations 2026-12-21", "tracks": 2}]));
    let done = json!({"playlist": "Recommendations 2026-12-21", "tracks": 2, "songs_back": ["a.mp3"], "taken": ["b.mp3"]});
    answer(&client, "undo --batch", done);
    tell(&client, "back");
    harness.click(Role::Button, BACK);
    until(&mut harness, "The songs are back: Recommendations 2026-12-21");
    assert!(shows(&harness, "1 song stayed away"));
    until(&mut harness, "back in the library");
    assert!(harness.find(Role::Button, BACK).is_none(), "it cannot be pressed twice");
    assert_eq!(calls(&client), [format!("undo --batch={BATCH}")]);
    harness.settle();
    harness.click(Role::Button, "Open");
    draw_until(&mut harness, "the playlist", |harness| {
        harness.app.browse.source == Source::Playlist("Recommendations 2026-12-21".into())
    });
}

#[test]
fn songs_that_cannot_come_back_have_words_and_no_button() {
    for (state, words) in
        [("back", Some("back in the library")), ("gone", Some("deleted for good")), ("", None)]
    {
        let (_client, harness) = went(state);
        assert!(harness.find(Role::Button, BACK).is_none(), "{state}");
        assert!(words.is_none_or(|words| shows(&harness, words)), "{state}");
    }
}

#[test]
fn what_musicctl_refuses_to_bring_back_is_said() {
    let (client, mut harness) = went("trash");
    let why = "These songs were deleted from the trash for good.";
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "UsageError", "message": why, "exit_code": 2}});
    client.answers.lock().unwrap().insert(0, ("undo --batch".into(), refused));
    harness.click(Role::Button, BACK);
    until(&mut harness, why);
    assert!(harness.app.shared.restored.is_none());
}
