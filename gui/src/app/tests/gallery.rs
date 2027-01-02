//! Every page with something on it, for somebody to look at in every theme.
//!
//! `TARAB_PICTURES=FOLDER cargo test gallery` makes the pictures.

use super::features::{answer, recent};
use super::home::{page, section, songs};
use super::player::{queue, report};
use super::*;

/// Music plays, and there is an answer for every page.
pub fn full_window() -> Harness<Gui> {
    full_window_with(usual()).1
}

pub fn full_window_with(setup: Setup) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start_with(setup);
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
    (client, harness)
}

/// What is shown now in the sizes and sides that a design is looked at in. It is as before afterwards.
pub fn look_in_sizes(harness: &mut Harness<Gui>, name: &str) {
    for (size, large, dark, kind) in [
        ((1366, 768), 1.0, false, "light"),
        ((1366, 768), 1.0, true, "dark"),
        ((900, 480), 1.0, false, "small"),
        ((900, 480), 1.5, false, "large-text"),
    ] {
        let theme = if dark { theme::dark(Tint::default()) } else { theme::light(Tint::default()) };
        harness.ctx.set_theme(theme);
        harness.ctx.set_system_text_scale(large);
        harness.resize(size.0, size.1);
        harness.settle();
        picture(harness, &format!("{name}-{kind}"));
    }
    harness.ctx.set_system_text_scale(1.0);
    harness.resize(1200, 760);
    harness.settle();
}

/// One picture for each page, on which `check` has a look too.
pub fn look_at_all(harness: &mut Harness<Gui>, name: &str, check: impl Fn(&Harness<Gui>, Page)) {
    visit_all(harness, |harness, page| {
        picture(harness, &format!("{name}-{page:?}"));
        check(harness, page);
    });
}

/// Calls `at` on each page once all of it is there.
pub fn visit_all(harness: &mut Harness<Gui>, mut at: impl FnMut(&mut Harness<Gui>, Page)) {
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
        at(harness, page);
    }
}

/// Puts `look` on as if Tarab said so.
pub fn wear(harness: &mut Harness<Gui>, theme: &Value) {
    let mut values: crate::look::Values = serde_json::from_value(theme["values"].clone()).unwrap();
    values.extend(serde_json::from_value::<crate::look::Values>(theme["corrected"].clone()).unwrap());
    let name = theme["name"].as_str().unwrap().to_owned();
    let look = crate::look::Look { theme: name, values, ..crate::look::Look::default() };
    harness.app.window.state.look = look;
    harness.settle();
}

/// The sides that `theme` has.
fn sides(theme: &Value) -> Vec<bool> {
    let has = |side: &str| theme["tags"].as_array().unwrap().contains(&side.into());
    [("light", false), ("dark", true)]
        .into_iter()
        .filter(|(side, _)| has(side))
        .map(|(_, dark)| dark)
        .collect()
}

/// Only its sizes decide what fits, so the others are the same in a small window.
fn has_own_shape(theme: &Value) -> bool {
    let usual = crate::look::Look::default().values;
    let sizes = ["corners", "row_height", "control_height", "text_size"];
    theme["name"] == "Tarab" || sizes.iter().any(|size| theme["values"][size] != usual[*size])
}

fn side_name(dark: bool) -> &'static str {
    if dark { "dark" } else { "light" }
}

/// A list with a song that plays and one that is selected, the menu of a row, a question, and the tab with the themes.
pub fn look_at_the_rest(harness: &mut Harness<Gui>, name: &str) {
    harness.app.page = Page::Tracks;
    harness.app.browse.select([1]);
    harness.settle();
    picture(harness, &format!("{name}-rows"));
    harness.app.shared.send(Box::new(|model, ui| {
        let text = "Their songs stay in the library.";
        model.shared.ask(ui, "Delete the playlist Mix?", text, "Delete", |_, _| {});
    }));
    harness.frame();
    harness.advance(Duration::from_secs(1));
    picture(harness, &format!("{name}-dialog"));
    harness.click(Role::Button, "Cancel");
    harness.app.model.show_setting("gui.theme");
    harness.leave();
    harness.settle();
    harness.advance(Duration::from_secs(1));
    picture(harness, &format!("{name}-look"));
    harness.app.settings = crate::screens::settings::Settings::default();
}

#[test]
fn every_page_can_be_looked_at_in_light_and_dark() {
    let mut harness = full_window();
    for dark in [false, true] {
        harness.ctx.set_system_dark(dark);
        look_at_all(&mut harness, &format!("gallery-{}", side_name(dark)), |_, _| {});
    }
}

/// `TARAB_THEMES=name,name` makes the pictures of only these; without `TARAB_PICTURES` there is nothing to see.
#[test]
fn every_page_can_be_looked_at_in_every_theme() {
    if std::env::var_os("TARAB_PICTURES").is_none() {
        return;
    }
    let wanted = std::env::var("TARAB_THEMES").unwrap_or_default();
    let all: Value = serde_json::from_str(THEMES).unwrap();
    let mut harness = full_window();
    let sizes = [((1200, 760), 1.0, "usual"), ((900, 480), 1.0, "small"), ((1200, 760), 1.6, "large")];
    for theme in all["themes"].as_array().unwrap() {
        let name = theme["name"].as_str().unwrap();
        if !wanted.is_empty() && !wanted.split(',').any(|it| it == name) {
            continue;
        }
        for dark in sides(theme) {
            harness.ctx.set_system_dark(dark);
            for &(size, large, kind) in &sizes[..if has_own_shape(theme) { 3 } else { 1 }] {
                harness.resize(size.0, size.1);
                harness.ctx.set_system_text_scale(large);
                wear(&mut harness, theme);
                let name = format!("{name}-{}-{kind}", side_name(dark));
                look_at_all(&mut harness, &name, |_, _| {});
                look_at_the_rest(&mut harness, &name);
            }
        }
    }
}
