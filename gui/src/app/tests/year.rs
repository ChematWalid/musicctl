//! The review of the year.

use cpui::Key;

use super::features::{answer, until, until_called};
use super::player::report;
use super::*;
use crate::state::covers::{Art, Covers};
use crate::theme::{Tint, dark};

/// The page "Your year" with made-up plays.
pub fn year_with(setup: Setup, review: Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start_with(setup);
    answer(&client, "wrapped", review);
    harness.app.model.open_year(None);
    wait(&mut harness, |gui| gui.year.review.value.is_some());
    (client, harness)
}

fn review() -> Value {
    serde_json::from_str(include_str!("year.json")).unwrap()
}

fn year() -> (Arc<Fake>, Harness<Gui>) {
    year_with(Setup::new(), review())
}

#[test]
fn every_chapter_fits_in_large_and_small_windows() {
    for (name, theme) in [("light", crate::theme::light(Tint::default())), ("dark", dark(Tint::default()))] {
        for (size, (w, h)) in [("large", (1400, 900)), ("small", (800, 560))] {
            let (_, mut harness) = year_with(Setup::new().theme(theme), review());
            harness.resize(w, h);
            for chapter in 0..15 {
                harness.app.model.year.go_to(chapter);
                wait(&mut harness, |gui| !gui.shared.covers.is_loading());
                picture(&harness, &format!("{name}-{size}-{chapter:02}"));
                let next = harness.get(Role::Button, "Next chapter").rect();
                assert!(next.y + next.h <= h as f32, "{size} {chapter}: {next:?}");
            }
        }
    }
}

/// The number of the open chapter, from 0.
fn open(harness: &Harness<Gui>) -> usize {
    harness.app.model.year.open()
}

fn press(harness: &mut Harness<Gui>, key: Key) -> usize {
    harness.key(key);
    harness.settle();
    open(harness)
}

#[test]
fn arrows_buttons_and_dots_go_through_the_chapters_and_stop_at_both_ends() {
    let (_, mut harness) = year();
    assert_eq!(press(&mut harness, Key::Left), 0);
    assert_eq!([press(&mut harness, Key::Right), press(&mut harness, Key::Right)], [1, 2]);
    assert_eq!(press(&mut harness, Key::Left), 1);
    harness.click(Role::Button, "Next chapter");
    harness.settle();
    assert!(shows(&harness, "Your song of 2026 is"));
    harness.click(Role::Button, "Previous chapter");
    harness.settle();
    assert_eq!(open(&harness), 1);
    harness.click(Role::Button, "Your listening clock");
    harness.settle();
    assert!(shows(&harness, "You are an evening listener"));
    harness.click(Role::Button, "Earlier years");
    harness.settle();
    assert!(shows(&harness, "Did you listen on Spotify before?"));
    assert_eq!(press(&mut harness, Key::Right), 14);
}

#[test]
fn space_goes_on_only_while_nothing_is_in_the_player() {
    let (client, mut harness) = year();
    keys::press(&mut harness, "space");
    harness.settle();
    assert_eq!(open(&harness), 1);
    report(&client, &mut harness, json!({}));
    calls(&client);
    keys::press(&mut harness, "space");
    assert_eq!(until_called(&client, &mut harness, "player pause"), ["player pause"]);
    assert_eq!(open(&harness), 1);
}

#[test]
fn nothing_moves_when_the_user_wants_less_motion() {
    let light = crate::theme::light(Tint::default());
    let (_, mut harness) = year_with(Setup::new().theme(cpui::Theme { motion: 0.0, ..light }), review());
    harness.app.model.year.go_to(9);
    wait(&mut harness, |gui| !gui.shared.covers.is_loading());
    harness.app.model.year.go_to(8);
    wait(&mut harness, |gui| !gui.shared.covers.is_loading());
    harness.app.model.year.go_to(9);
    harness.frame();
    let at_once = harness.snapshot().pixels.clone();
    harness.settle();
    assert!(at_once == harness.snapshot().pixels, "the chapter is in its place at once");
}

#[test]
fn the_top_songs_play_and_become_a_playlist() {
    let (client, mut harness) = year();
    calls(&client);
    harness.click(Role::Button, "Play top songs");
    let asked = until_called(&client, &mut harness, "query").remove(0);
    assert!(asked.starts_with("query -- library | where file~") && asked.contains("Late Weather"), "{asked}");
    assert!(asked.ends_with(" | sort plays | play --background"), "{asked}");

    let mut saved = review();
    saved["saved"] = json!({"playlist": "Top Songs 2026", "songs": 41, "missing": 6, "refreshed": {}});
    answer(&client, "wrapped", saved);
    harness.click(Role::Button, "Save as playlist");
    until(&mut harness, "Saved 41 songs as “Top Songs 2026”");
    assert!(shows(&harness, "6 more are not in your library."));
    assert!(calls(&client).contains(&"wrapped 2026 --only=songs --save".to_owned()));
}

#[test]
fn another_year_is_told_from_its_beginning() {
    let (client, mut harness) = year();
    harness.app.model.year.go_to(5);
    harness.frame();
    let mut before = review();
    before["year"] = 2025.into();
    before["chapters"].as_array_mut().unwrap().truncate(2);
    answer(&client, "wrapped 2025", before);
    calls(&client);
    harness.click(Role::ComboBox, "Year");
    harness.settle();
    harness.click(Role::ListBoxOption, "2025");
    wait(&mut harness, |gui| gui.model.year.review.value.as_ref().is_some_and(|it| it.year == 2025));
    assert_eq!(calls(&client), ["wrapped 2025"]);
    assert_eq!(open(&harness), 0);
    assert_eq!(harness.all(Role::Button).iter().filter(|it| it.name() == Some("Your genres")).count(), 0);
}

#[test]
fn a_chapter_that_the_window_does_not_know_shows_its_headline() {
    let mut newer = review();
    newer["chapters"] = json!([{"id": "weather", "title": "Your weather", "headline": "You like the rain.",
                                "data": {"rain": 3}, "files": [], "note": ""}]);
    let (_, harness) = year_with(Setup::new(), newer);
    assert!(shows(&harness, "You like the rain."));
}

#[test]
fn a_year_without_plays_says_how_to_count_and_where_to_get_them() {
    let nothing = json!({"year": 2026, "years": [], "note": "There are no plays.", "chapters": [],
        "action": "count_plays"});
    let (client, mut harness) = year_with(Setup::new(), nothing);
    picture(&harness, "nothing");
    assert!(shows(&harness, "There are too few plays of 2026."));
    assert!(harness.find(Role::Button, "Choose the file…").is_some());
    harness.click(Role::Button, "Count what I listen to");
    let lines = until_called(&client, &mut harness, "timer enable");
    assert!(lines.contains(&"timer enable watch".to_owned()), "{lines:?}");
}

#[test]
fn plays_from_spotify_are_added_and_the_year_is_told_again() {
    let (client, mut harness) = year();
    harness.app.model.year.go_to(14);
    harness.settle();
    calls(&client);
    answer(
        &client,
        "history import",
        json!({"plays": 5000, "added": 4884, "first": "2024-01-05T06:55:16+00:00",
                                            "last": "2026-12-22T22:59:52+00:00"}),
    );
    harness.click(Role::Button, "Choose the file…");
    harness.app.shared.choose_there(vec!["/music/my_spotify_data.zip".into()]);
    until(&mut harness, "4,884 plays added");
    assert!(shows(&harness, "The oldest is from 5 January 2024."));
    let calls = until_called(&client, &mut harness, "wrapped");
    assert_eq!(calls[0], "history import -- /music/my_spotify_data.zip", "{calls:?}");
}

#[test]
fn a_chapter_is_saved_as_a_picture() {
    let folder = std::env::temp_dir().join(format!("musicctl-gui-picture-{}", std::process::id()));
    std::fs::create_dir_all(&folder).unwrap();
    let (_, mut harness) = year();
    for (chapter, name) in [(2, "songs.png"), (9, "repeat.png"), (12, "months.png")] {
        harness.app.model.year.go_to(chapter);
        wait(&mut harness, |gui| !gui.shared.covers.is_loading());
        let file = folder.join(name);
        harness.click(Role::Button, "Save as picture");
        harness.app.shared.choose_there(vec![file.clone()]);
        until(&mut harness, &format!("Saved the picture to {}", file.display()));
        let png = std::fs::read(&file).unwrap();
        assert_eq!(cpui::Bitmap::from_png(&png).unwrap().size(), (1800, 1125));
        if let Some(shots) = std::env::var_os("MUSICCTL_PICTURES") {
            std::fs::write(std::path::Path::new(&shots).join(format!("saved-{name}")), png).unwrap();
        }
    }
    std::fs::remove_dir_all(&folder).unwrap();
}

#[test]
fn home_leads_to_the_year_around_its_end() {
    let (client, mut harness) = start();
    let card = |harness: &Harness<Gui>| harness.find(Role::Button, "Look back").is_some();
    harness.app.page = Page::Home;
    wait(&mut harness, |gui| gui.model.home.page.value.is_some());
    assert!(!card(&harness), "in July");
    harness.app.home.today = || cpui::Date::new(2027, 1, 31).unwrap();
    harness.settle();
    picture(&harness, "home");
    assert!(shows(&harness, "Your 2026 in music"));
    answer(&client, "wrapped", review());
    calls(&client);
    harness.click(Role::Button, "Look back");
    wait(&mut harness, |gui| gui.model.year.review.value.is_some());
    assert_eq!((harness.app.page, calls(&client)), (Page::Year, vec!["wrapped 2026".to_owned()]));
}

#[test]
fn statistics_lead_to_the_year() {
    let (client, mut harness) = start();
    answer(&client, "wrapped", review());
    harness.app.page = Page::Stats;
    harness.settle();
    harness.click(Role::Button, "Your year");
    wait(&mut harness, |gui| gui.model.year.review.value.is_some());
    assert_eq!(harness.app.page, Page::Year);
}

/// Shows one cover twice, as the large one of a chapter is also in its ranking.
struct Twice(Covers, Vec<Art>);

impl App for Twice {
    fn ui(&mut self, ui: &mut Ui<'_>) {
        self.1 = vec![self.0.track(ui, "One.mp3", 40.0), self.0.track(ui, "One.mp3", 40.0)];
    }
}

#[test]
fn a_picture_has_every_cover_however_often_it_is_on_it() {
    let mut harness = Harness::new(Twice(Covers::default(), Vec::new()));
    harness.frame();
    while harness.app.0.read_missing(&Fake::default()).unwrap() {
        harness.frame();
    }
    assert!(harness.app.1.iter().all(|art| matches!(art, Art::Picture(_))));
}
