//! The one way back that all pages have: the button, the key and the mouse.

use super::features::{answer, recent};
use super::setup::{start_empty, state};
use super::*;
use crate::state::smart::Rule;
use crate::state::tabs::{Beside, StatsTab};
use crate::state::trail::{Scrolled, Trail};

/// How many buttons lead back; the editor of a theme has one of this name for a colour.
fn ways(harness: &Harness<Gui>) -> usize {
    harness.all(Role::Button).iter().filter(|it| it.name() == Some("Back")).count()
}

fn show(harness: &mut Harness<Gui>, page: Page) {
    harness.app.page = page;
    harness.settle();
}

fn press_back(harness: &mut Harness<Gui>) {
    harness.click(Role::Button, "Back");
    wait(harness, idle);
}

/// A window that was just opened on this page.
fn begin_at(harness: &mut Harness<Gui>, page: Page) {
    harness.app.page = page;
    harness.app.trail = Trail::default();
    harness.settle();
}

#[test]
fn every_page_leads_back_to_the_one_before() {
    let (client, mut harness) = start();
    for playing in [false, true] {
        if playing {
            play(&client, &mut harness, "One.mp3", 20.0);
        }
        for page in Page::ALL {
            let before = if page == Page::Upkeep { Page::Stats } else { Page::Upkeep };
            show(&mut harness, before);
            show(&mut harness, page);
            assert_eq!(ways(&harness), 1, "{page:?}");
            picture(&harness, &format!("back-{page:?}-{playing}"));
            press_back(&mut harness);
            assert_eq!(harness.app.page, before, "{page:?}");
        }
    }
}

#[test]
fn without_a_page_before_it_leads_to_where_the_page_belongs() {
    let (_, mut harness) = start();
    harness.app.browse.source = Source::Library;
    for page in Page::ALL {
        begin_at(&mut harness, page);
        let Some(parent) = page.parent() else {
            assert_eq!(ways(&harness), 0, "{page:?} is at the top");
            continue;
        };
        press_back(&mut harness);
        assert_eq!(harness.app.page, parent, "{page:?}");
        assert_eq!(
            ways(&harness),
            usize::from(parent.parent().is_some()),
            "{page:?}: it does not go in a circle"
        );
    }
}

#[test]
fn a_list_of_songs_leads_to_the_lists_like_it() {
    let (_, mut harness) = start();
    for (source, parent) in [
        (Source::Playlist("Mix".into()), Page::Playlists),
        (Source::Artist("A".into()), Page::Artists),
        (Source::Album { artist: "A".into(), album: "B".into() }, Page::Albums),
        (Source::Search("one".into()), Page::Tracks),
    ] {
        harness.app.browse.source = source.clone();
        begin_at(&mut harness, Page::Tracks);
        press_back(&mut harness);
        assert_eq!(harness.app.page, parent, "{source:?}");
    }
    assert_eq!(harness.app.browse.source, Source::Library);
}

/// "Mix" with a filter, scrolled, and a song selected in it.
pub fn narrowed() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    let song = |i| json!({"index": i, "label": format!("A - S{i}"), "artist": "A", "title": format!("S{i}"), "file": format!("S{i}.mp3"), "duration": 60});
    let songs: Vec<_> = (1..=60).map(song).collect();
    answer(&client, "list --where", json!(songs));
    answer(&client, "list -- Mix", json!(songs));
    play(&client, &mut harness, "One.mp3", 20.0);
    filter_by(&mut harness, "genre:rap");
    wait(&mut harness, |gui| idle(gui) && gui.browse.shown().len() == 60);
    harness.key(cpui::Key::Escape);
    harness.settle();
    harness.scroll_at((700.0, 500.0), 0.0, 900.0);
    harness.settle();
    harness.app.browse.selection = [20].into();
    harness.settle();
    (client, harness)
}

#[test]
fn back_from_what_plays_restores_the_filter_the_selection_and_the_place() {
    for lead in ["Now playing", "Up next"] {
        let (_, mut harness) = narrowed();
        let place = harness.app.shared.here.scrolled;
        assert_ne!(place, Scrolled::default());
        harness.click(Role::Button, lead);
        harness.settle();
        assert_eq!(harness.app.page, Page::Playing);
        press_back(&mut harness);
        let browse = &harness.app.browse;
        assert_eq!((harness.app.page, &browse.source), (Page::Tracks, &Source::Playlist("Mix".into())));
        assert_eq!(browse.applied_filter, "genre:rap", "{lead}");
        assert!(browse.selection.iter().eq([&20]), "{lead}");
        assert_eq!(harness.app.shared.here.scrolled, place, "{lead}");
    }
}

#[test]
fn back_opens_the_part_of_the_page_that_was_open() {
    let (_, mut harness) = start();
    harness.app.shared.here.tabs.stats = StatsTab::Habits;
    show(&mut harness, Page::Stats);
    show(&mut harness, Page::Upkeep);
    harness.app.shared.here.tabs.stats = StatsTab::Library;
    show(&mut harness, Page::Stats);
    show(&mut harness, Page::Upkeep);
    for tab in [StatsTab::Library, StatsTab::Habits] {
        press_back(&mut harness);
        assert_eq!((harness.app.page, harness.app.shared.here.tabs.stats), (Page::Stats, tab));
        press_back(&mut harness);
    }
}

#[test]
fn back_restores_the_filter_of_the_playlists() {
    let (_, mut harness) = start();
    show(&mut harness, Page::Playlists);
    harness.app.overview.filter = "mi".into();
    harness.settle();
    show(&mut harness, Page::Stats);
    harness.app.overview.clear_filters();
    press_back(&mut harness);
    assert_eq!(harness.app.overview.filter, "mi");
}

/// The list is as high as many runs.
#[test]
fn back_leads_to_the_same_run() {
    let (client, mut harness) = start();
    let run = |i: i32| recent(&i.to_string(), 0.1, &format!("sync {i}"), &format!("Run {i}"), Value::Null);
    answer(&client, "activity", json!((0..60).map(run).collect::<Vec<_>>()));
    harness.app.shared.activity.reload();
    show(&mut harness, Page::Activity);
    wait(&mut harness, |gui| gui.shared.activity.value.as_ref().is_some_and(|it| it.len() == 60));
    harness.scroll_at((700.0, 500.0), 0.0, 900.0);
    harness.settle();
    let place = harness.app.shared.here.scrolled;
    assert_ne!(place, Scrolled::default());
    harness.click(Role::Link, "Settings");
    harness.settle();
    press_back(&mut harness);
    assert_eq!((harness.app.page, harness.app.shared.here.scrolled), (Page::Activity, place));
}

#[test]
fn a_rule_is_left_for_the_list_that_it_was_opened_from() {
    let (_, mut harness) = start();
    for before in [Page::Tracks, Page::Smart] {
        show(&mut harness, before);
        harness.app.model.smart.write(Rule { name: "Rap".into(), ..Rule::default() }, false);
        show(&mut harness, Page::Smart);
        assert_eq!(ways(&harness), 1);
        press_back(&mut harness);
        assert_eq!(harness.app.page, before);
        assert!(!harness.app.model.smart.is_writing(), "{before:?}");
    }
}

/// Home would lead to the guide again at once.
#[test]
fn the_first_start_has_no_way_back_that_leads_nowhere() {
    let (_, mut harness) = start_empty(state(0));
    assert_eq!(harness.app.page, Page::Setup);
    begin_at(&mut harness, Page::Setup);
    assert_eq!(ways(&harness), 0);
    assert!(harness.find(Role::Button, "I will do it myself").is_some());
}

#[test]
fn what_is_beside_the_cover_is_no_step_of_its_own() {
    let (client, mut harness) = start();
    play(&client, &mut harness, "One.mp3", 20.0);
    harness.click(Role::Button, "Now playing");
    harness.settle();
    harness.click(Role::RadioButton, "Up next");
    harness.settle();
    assert_eq!(harness.app.shared.here.tabs.beside, Beside::UpNext);
    press_back(&mut harness);
    assert_eq!(harness.app.page, Page::Tracks);
}

fn apart(a: cpui::Rect, b: cpui::Rect) -> bool {
    a.right() <= b.x || b.right() <= a.x || a.bottom() <= b.y || b.bottom() <= a.y
}

/// The cover fills most of a low window.
#[test]
fn the_way_back_from_what_plays_covers_nothing() {
    let (client, mut harness) = start();
    play(&client, &mut harness, "One.mp3", 20.0);
    for (width, height) in [size::WINDOW_MIN, (900.0, 480.0), (1200.0, 760.0)] {
        harness.resize(width as u32, height as u32);
        for beside in [Beside::Lyrics, Beside::UpNext] {
            harness.app.shared.here.tabs.beside = beside;
            show(&mut harness, Page::Playing);
            picture(&harness, &format!("back-playing-{width}-{beside:?}"));
            let back = harness.get(Role::Button, "Back").rect();
            let all = [Role::Button, Role::Link, Role::RadioButton, Role::Image]
                .into_iter()
                .flat_map(|role| harness.all(role));
            let covered = all.filter(|it| it.name() != Some("Back") && !apart(it.rect(), back));
            assert_eq!(covered.count(), 0, "{width}: {beside:?}");
        }
    }
}
