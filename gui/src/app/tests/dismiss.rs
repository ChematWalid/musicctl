//! What a control opens, it closes when it is used again; what is only chosen stays.

use cpui::Shortcut;

use super::features::answer;
use super::way_back::narrowed;
use super::*;
use crate::state::library::Kind;
use crate::state::tabs::{Beside, StatsTab};

fn press(harness: &mut Harness<Gui>, key: &str) {
    harness.shortcut(Shortcut::parse(key).unwrap());
    harness.settle();
}

fn click(harness: &mut Harness<Gui>, role: Role, name: &str) {
    harness.click(role, name);
    harness.settle();
}

fn playing() -> Harness<Gui> {
    let (client, mut harness) = start();
    play(&client, &mut harness, "One.mp3", 20.0);
    harness
}

fn seen(harness: &Harness<Gui>) -> (Page, Beside) {
    (harness.app.page, harness.app.shared.here.tabs.beside)
}

#[test]
fn what_plays_closes_with_the_control_that_opened_it() {
    for (name, close, beside) in
        [("Up next", "Close Up next", Beside::UpNext), ("Now playing", "Now playing", Beside::Lyrics)]
    {
        let (_, mut harness) = narrowed();
        let place = harness.app.shared.here.scrolled;
        click(&mut harness, Role::Button, name);
        assert_eq!(seen(&harness), (Page::Playing, beside));
        harness.click(Role::Button, close);
        wait(&mut harness, idle);
        assert_eq!(harness.app.page, Page::Tracks, "{name}");
        assert_eq!(harness.app.browse.applied_filter, "genre:rap", "{name}");
        assert!(harness.app.browse.selection.iter().eq([&20]), "{name}");
        assert_eq!(harness.app.shared.here.scrolled, place, "{name}");
    }
}

/// How much of `area` has the colour that lies behind a control under the pointer.
fn lit(harness: &Harness<Gui>, area: cpui::Rect) -> f32 {
    let shot = harness.snapshot();
    let inside = |at: f32, len: f32| (at as usize + 2)..((at + len) as usize - 2);
    let all: Vec<u32> = inside(area.y, area.h)
        .flat_map(|y| inside(area.x, area.w).map(move |x| (x, y)))
        .map(|(x, y)| shot.pixels[y * shot.width as usize + x])
        .collect();
    let shelf = shot.pixels[(area.y as usize - 3) * shot.width as usize + area.x as usize + 2];
    all.iter().filter(|pixel| **pixel != shelf).count() as f32 / all.len() as f32
}

#[test]
fn what_is_open_does_not_look_as_if_the_pointer_was_on_it() {
    for (name, close) in [("Up next", "Close Up next"), ("Now playing", "Now playing")] {
        let mut harness = playing();
        harness.leave();
        harness.settle();
        let before = lit(&harness, harness.get(Role::Button, name).rect());
        click(&mut harness, Role::Button, name);
        harness.leave();
        harness.settle();
        picture(&harness, &format!("open-{name}"));
        let area = harness.get(Role::Button, close).rect();
        let open = lit(&harness, area);
        assert!((open - before).abs() < 0.1, "{name}: {before} closed, {open} open");
        harness.move_to((area.x + area.w / 2.0, area.y + area.h / 2.0));
        harness.settle();
        assert!(lit(&harness, area) > 0.8, "{name}: the pointer still lights it up");
    }
}

#[test]
fn its_keys_do_the_same() {
    let mut harness = playing();
    for key in ["q", "mod-5"] {
        press(&mut harness, key);
        assert_eq!(harness.app.page, Page::Playing, "{key}");
        press(&mut harness, key);
        assert_eq!(harness.app.page, Page::Tracks, "{key}");
    }
}

#[test]
fn what_was_opened_over_the_lyrics_leads_back_to_them() {
    let mut harness = playing();
    click(&mut harness, Role::Button, "Now playing");
    let about = harness.get(Role::Button, "Now playing").node.description().map(str::to_owned);
    assert_eq!(about.as_deref(), Some("Song. Press again to close."));
    click(&mut harness, Role::Button, "Up next");
    assert_eq!(seen(&harness), (Page::Playing, Beside::UpNext));
    click(&mut harness, Role::Button, "Close Up next");
    assert_eq!(seen(&harness), (Page::Playing, Beside::Lyrics));
    click(&mut harness, Role::Button, "Now playing");
    assert_eq!(harness.app.page, Page::Tracks);
}

#[test]
fn without_a_place_before_it_closes_too() {
    let mut harness = playing();
    harness.app.page = Page::Playing;
    harness.app.trail = Default::default();
    harness.settle();
    click(&mut harness, Role::Button, "Now playing");
    assert_eq!(harness.app.page, Page::Home);
}

#[test]
fn panels_and_groups_close_in_place() {
    let (_, mut harness) = start();
    harness.app.window.state.sidebar.open.clear();
    for open in [true, false] {
        press(&mut harness, "i");
        assert_eq!(harness.app.tracks.pane, open);
        click(&mut harness, Role::Button, "Tools");
        assert_eq!(harness.app.window.state.sidebar.open.contains("tools"), open);
    }
    for collapsed in [true, false] {
        press(&mut harness, "mod-b");
        assert_eq!(harness.app.window.state.sidebar.collapsed, collapsed);
    }
    assert_eq!(harness.app.page, Page::Tracks);
}

#[test]
fn the_list_of_keys_closes_with_its_key() {
    let (_, mut harness) = start();
    for open in [true, false] {
        press(&mut harness, "f1");
        assert_eq!(harness.find(Role::Dialog, "Keyboard shortcuts").is_some(), open);
    }
}

#[test]
fn the_question_about_logging_out_closes_with_its_button() {
    let (client, mut harness) = start();
    let account = json!([{"service": "spotify", "state": "connected", "user": "me"}]);
    answer(&client, "auth status", account);
    harness.app.model.show_setting("logins");
    draw_until(&mut harness, "the login", |harness| {
        harness.find(Role::Button, "Log out of Spotify").is_some()
    });
    harness.settle();
    for open in [true, false] {
        click(&mut harness, Role::Button, "Log out of Spotify");
        assert_eq!(harness.find(Role::Button, "Log out now").is_some(), open);
    }
}

#[test]
fn what_is_chosen_stays_when_it_is_chosen_again() {
    let mut harness = playing();
    for _ in 0..2 {
        click(&mut harness, Role::Link, "Statistics");
        assert_eq!(harness.app.page, Page::Stats);
    }
    for _ in 0..2 {
        click(&mut harness, Role::Tab, "Habits");
        assert!(harness.app.shared.here.tabs.stats == StatsTab::Habits);
    }
    click(&mut harness, Role::Link, "Playlists");
    for _ in 0..2 {
        click(&mut harness, Role::RadioButton, "Mine");
        assert_eq!(harness.app.overview.kind, Some(Kind::Own));
    }
    click(&mut harness, Role::Button, "Now playing");
    for _ in 0..2 {
        click(&mut harness, Role::RadioButton, "Up next");
        assert_eq!(seen(&harness), (Page::Playing, Beside::UpNext));
    }
}

/// Pictures of what was changed, in the sizes, themes and text sizes that people have.
#[test]
fn the_changed_pages_can_be_looked_at() {
    for (theme, colours) in [("light", theme::light(Tint::default())), ("dark", theme::dark(Tint::default()))]
    {
        for (width, height, text) in [(1366, 768, 1.0), (900, 480, 1.0), (1366, 768, 1.5)] {
            let (client, mut harness) = start();
            answer(&client, "setup", setup::state(3));
            harness.ctx.set_system_dark(theme == "dark");
            harness.ctx.set_theme(colours);
            harness.ctx.set_system_text_scale(text);
            harness.resize(width, height);
            play(&client, &mut harness, "One.mp3", 20.0);
            let look = |harness: &mut Harness<Gui>, name: &str| {
                wait(harness, |gui| !gui.shared.covers.is_loading());
                let back = harness.get(Role::Button, "Back").rect();
                assert!(back.w >= 24.0 && back.h >= 24.0, "{name}: {back:?}");
                picture(harness, &format!("{name}-{theme}-{width}-{text}"));
            };
            harness.app.page = Page::Programs;
            look(&mut harness, "programs");
            harness.app.model.show_setting("setup");
            look(&mut harness, "settings-library");
            harness.app.page = Page::Activity;
            look(&mut harness, "activity");
            harness.app.page = Page::Setup;
            harness.app.model.setup.step = 3;
            look(&mut harness, "setup");
            click(&mut harness, Role::Button, "Now playing");
            look(&mut harness, "lyrics-open");
            click(&mut harness, Role::Button, "Up next");
            look(&mut harness, "up-next-open");
        }
    }
}
