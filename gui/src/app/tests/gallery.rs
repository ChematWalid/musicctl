//! Every page with something on it, for somebody to look at in every theme.
//!
//! `MUSICCTL_PICTURES=FOLDER cargo test gallery` makes the pictures.

use super::features::{answer, recent};
use super::home::{page, section, songs};
use super::player::{queue, report};
use super::*;

/// Music plays, and there is an answer for every page.
fn full_window() -> Harness<Gui> {
    let (client, mut harness) = start();
    let day = json!({"name": "Mix", "weekday": "Monday", "made_on": "2026-06-29", "seeds": [],
                     "reason": "Because you like A", "tracks": 20, "today": false});
    let suggested = |i: usize| {
        json!({"artist": "New", "title": format!("Found {i}"), "url": format!("https://youtu.be/{i:011}"),
               "seed": "A - One", "duration": 185})
    };
    let lists = [section("Yours", "playlists", &json!([{"name": "Mix", "tracks": 3}]))];
    let sections: Vec<_> = [songs("Often", 8), songs("New", 8)].into_iter().chain(lists).collect();
    let runs = json!([
        recent("1", 0.1, "backup", "Made a backup", Value::Null),
        recent("2", 0.2, "sync spotify", "Sync Spotify", "No network".into()),
    ]);
    let top = json!([{"track": "A - One", "plays": 5, "file": "One.mp3"}, {"track": "A - Two", "plays": 3}]);
    let rules = json!([{"name": "Built", "tracks": 4, "played_min": 3, "limit": 50, "sort": "plays"}]);
    let line = |n: usize| json!({"start": n * 2, "end": n * 2 + 2, "text": format!("Line {n} of the song"), "words": []});
    let lines: Vec<_> = (0..40).map(line).collect();
    let song = json!({"title": "Song", "artist": "A", "artists": ["A"], "file": "One.mp3", "timed": lines});
    for (command, data) in [
        ("home", page(&sections)),
        ("recommend days", json!({"due": false, "mode": "ask", "size": 20, "days": [day], "last_run": null})),
        ("recommend last", json!({"recommendations": (0..6).map(suggested).collect::<Vec<_>>()})),
        ("activity", runs),
        ("stats", json!({"total_plays": 9, "top_tracks": top, "top_artists": [{"artist": "A", "plays": 8}]})),
        ("smart list", rules),
        ("show", song),
        ("wrapped", serde_json::from_str(include_str!("year.json")).unwrap()),
        ("artists", json!([{"name": "A", "tracks": 3, "albums": 1, "plays": 9, "file": "One.mp3"}])),
        ("albums", json!([{"name": "Red", "artist": "A", "tracks": 3, "plays": 9, "file": "One.mp3"}])),
        ("doctor", json!([{"check": "pins", "severity": "warning", "message": "2 pins lead nowhere"}])),
    ] {
        answer(&client, command, data);
    }
    harness.app.shared.activity.reload();
    harness.app.suggestions.reload();
    harness.app.daily.reload();
    harness.app.model.home.reload();
    report(
        &client,
        &mut harness,
        json!({"title": "One", "file": "One.mp3", "artist": "A", "source": {"kind": "playlist", "name": "Mix"}}),
    );
    answer(&client, "player queue", queue(&["One", "Two", "Three"], 0));
    harness
}

/// One picture for each page.
fn look_at_all(harness: &mut Harness<Gui>, name: &str) {
    for page in Page::ALL {
        if page == Page::Year {
            harness.app.model.open_year(None);
        }
        harness.app.page = page;
        for _ in 0..4 {
            harness.settle();
            std::thread::sleep(Duration::from_millis(40));
        }
        wait(harness, |gui| !gui.shared.covers.is_loading() && !gui.shared.editing);
        picture(harness, &format!("{name}-{page:?}"));
    }
}

#[test]
fn every_page_can_be_looked_at_in_light_and_dark() {
    let mut harness = full_window();
    for (dark, side) in [(false, "light"), (true, "dark")] {
        harness.ctx.set_themes(crate::theme::light(Tint::default()), crate::theme::dark(Tint::default()));
        harness.ctx.set_system_dark(dark);
        look_at_all(&mut harness, &format!("gallery-{side}"));
    }
}
