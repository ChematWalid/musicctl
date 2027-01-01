//! The GUI without the bar of the system: its own buttons for the window, and nothing else at their place.

use cpui::{FrameOutput, Rect};

use super::gallery::{full_window, visit_all, wear};
use super::*;
use crate::platform::title_bar::draws_own_bar;

const NAMES: [&str; 3] = ["Minimize", "Maximize", "Close"];

/// The lyrics of the gallery: a line that has passed is cut off at the choice above them.
const SCROLLED_AWAY: &str = "Line ";

const PRESSED: [Role; 16] = [
    Role::Button,
    Role::Link,
    Role::Tab,
    Role::TextInput,
    Role::PasswordInput,
    Role::MultilineTextInput,
    Role::CheckBox,
    Role::RadioButton,
    Role::Slider,
    Role::ComboBox,
    Role::Switch,
    Role::SpinButton,
    Role::SearchInput,
    Role::Row,
    Role::ColumnHeader,
    Role::Heading,
];

fn with_own_bar(harness: &mut Harness<Gui>) {
    harness.app.shared.opened.own_bar = true;
    harness.settle();
}

fn start_own() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    with_own_bar(&mut harness);
    (client, harness)
}

/// The place of the three, at the top right corner.
fn corner(harness: &mut Harness<Gui>) -> Rect {
    let (width, height) = size::WINDOW_BUTTON;
    let right = harness.snapshot().width as f32;
    Rect::new(right - 3.0 * width, 0.0, 3.0 * width, height)
}

/// Fails if something that can be pressed or read as a title is under the buttons.
fn assert_clear(harness: &mut Harness<Gui>, what: &str) {
    let corner = corner(harness);
    let closes = harness.all(Role::Button).into_iter().filter(|it| it.name() == Some("Close"));
    let close = closes.map(|it| it.rect()).min_by(|a, b| a.y.total_cmp(&b.y)).unwrap();
    assert_eq!((close.right(), close.w, close.h), (corner.right(), 46.0, 32.0), "{what}");
    let names = ["Minimize", "Maximize", "Restore", "Close"];
    let on_it = |it: &Rect| {
        it.w > 0.0
            && it.h > 0.0
            && it.right() > corner.x + 0.5
            && it.y < corner.bottom() - 0.5
            && it.x < corner.right()
            && it.bottom() > 0.0
    };
    for role in PRESSED {
        for it in harness.all(role).into_iter().filter(|it| on_it(&it.rect())) {
            let name = it.name().unwrap_or_default().to_owned();
            if name.starts_with(SCROLLED_AWAY) {
                continue;
            }
            let own = role == Role::Button && it.rect().y == 0.0 && names.contains(&name.as_str());
            assert!(own, "{what}: {role:?} {name:?} at {:?} is under the buttons", it.rect());
        }
    }
}

#[test]
fn the_system_draws_the_bar_or_the_gui_does() {
    let (options, gui) = opened(Arc::new(Fake::default()), Window::default(), false);
    assert_eq!((options.decorations, gui.shared.opened.own_bar), (!draws_own_bar(), draws_own_bar()));
}

#[test]
fn with_the_bar_of_the_system_there_are_no_buttons() {
    let (_, mut harness) = start();
    assert!(NAMES.iter().all(|name| harness.find(Role::Button, name).is_none()));
    assert!(!harness.drag_at((600.0, 5.0), (640.0, 30.0)).drag_window);
}

#[test]
fn the_buttons_are_as_large_and_where_windows_has_them() {
    let (_, harness) = start_own();
    for (i, name) in NAMES.into_iter().enumerate() {
        let place = harness.get(Role::Button, name).rect();
        let left = 1200.0 - size::WINDOW_BUTTON.0 * (3 - i) as f32;
        assert_eq!((place.x, place.y, place.w, place.h), (left, 0.0, 46.0, 32.0), "{name}");
    }
    let snap = harness.ctx.maximize_button().expect("Snap Layouts open there");
    assert_eq!((snap.x, snap.w), (1200.0 - 2.0 * 46.0, 46.0));
}

#[test]
fn the_buttons_do_what_they_say() {
    let (_, mut harness) = start_own();
    assert!(harness.click(Role::Button, "Minimize").minimize_window);
    assert_eq!(harness.click(Role::Button, "Maximize").window_maximized, Some(true));
    harness.ctx.set_window_maximized(true);
    harness.settle();
    assert_eq!(harness.click(Role::Button, "Restore").window_maximized, Some(false));
    assert!(harness.click_at((1199.0, 1.0)).request_close, "also in the corner");
    assert!(harness.focused().is_none(), "Space goes on to belong to the music");
}

#[test]
fn the_question_about_the_music_can_be_seen_and_the_window_still_minimized() {
    let (client, mut harness) = start_own();
    play(&client, &mut harness, "Song.mp3", 1.0);
    client.own_player(Some("mpv"));
    assert!(harness.click(Role::Button, "Close").request_close);
    assert!(!harness.app.close_requested(WindowId::MAIN));
    harness.settle();
    assert!(harness.find(Role::Button, "Keep playing").is_some());
    picture(&harness, "own-bar-closing");
    assert!(harness.click(Role::Button, "Minimize").minimize_window);
    assert!(harness.find(Role::Button, "Keep playing").is_some(), "it is still asked");
}

#[test]
fn the_empty_top_moves_the_window_and_what_is_there_keeps_its_clicks() {
    let (_, mut harness) = start_own();
    let dragged = |harness: &mut Harness<Gui>, from: (f32, f32)| -> FrameOutput {
        harness.press_at(from);
        harness.move_to((from.0 + 30.0, from.1 + 20.0));
        let output = harness.output().clone();
        harness.release();
        harness.settle();
        output
    };
    for (place, x) in [("the sidebar", 100.0), ("the page", 700.0)] {
        assert!(dragged(&mut harness, (x, 9.0)).drag_window, "{place}");
        harness.advance(Duration::from_secs(1));
    }
    assert!(harness.secondary_click_at((700.0, 9.0)).window_menu.is_some());
    let home = harness.get(Role::Link, "Home").center();
    assert!(!dragged(&mut harness, home).drag_window, "a page of the sidebar");
    harness.click(Role::Link, "Home");
    harness.settle();
    assert_eq!(harness.app.page, Page::Home);
    harness.advance(Duration::from_secs(1));
    harness.click_at((700.0, 9.0));
    assert!(harness.click_at((700.0, 9.0)).title_bar_double_click);
}

#[test]
fn the_low_sidebar_that_scrolls_moves_the_window_too() {
    let (_, mut harness) = start_own();
    harness.resize(900, 480);
    harness.settle();
    harness.press_at((20.0, 7.0));
    assert!(harness.move_to((60.0, 27.0)).drag_window);
}

#[test]
fn tab_passes_over_the_buttons() {
    let (_, mut harness) = start_own();
    for _ in 0..80 {
        harness.key(cpui::Key::Tab);
        let name = harness.focused().and_then(|it| it.name().map(str::to_owned));
        assert!(!name.is_some_and(|name| NAMES.contains(&name.as_str())));
    }
}

#[test]
fn nothing_on_any_page_is_under_the_buttons() {
    all_is_clear(full_window(), "own-bar");
}

#[test]
fn nothing_is_under_the_buttons_with_a_wide_font() {
    let setup = usual().fonts(super::any_font::wide());
    all_is_clear(super::gallery::full_window_with(setup).1, "own-bar-wide");
}

/// The large text comes last: it stays.
fn all_is_clear(mut harness: Harness<Gui>, name: &str) {
    with_own_bar(&mut harness);
    for (width, height, scale) in
        [(1200, 760, 1.0), (900, 480, 1.0), (1920, 1040, 1.0), (1200, 760, 1.6), (900, 480, 1.6)]
    {
        harness.resize(width, height);
        harness.ctx.set_window_maximized(width == 1920);
        harness.ctx.set_system_text_scale(scale);
        let size = format!("{name}-{width}-{scale}");
        visit_all(&mut harness, |harness, page| {
            picture(harness, &format!("{size}-{page:?}"));
            assert_clear(harness, &format!("{size}: {page:?}"));
        });
        details_and_choices(&mut harness, &size);
    }
}

/// The details of a song, what is beside the cover, and the dialogs, which are in front.
fn details_and_choices(harness: &mut Harness<Gui>, size: &str) {
    harness.app.page = Page::Playing;
    harness.app.shared.here.tabs.beside = crate::state::tabs::Beside::UpNext;
    harness.settle();
    assert_clear(harness, &format!("{size}: Up next"));
    harness.app.shared.here.tabs.beside = crate::state::tabs::Beside::Lyrics;
    harness.app.page = Page::Tracks;
    harness.app.tracks.pane = true;
    harness.settle();
    harness.click_at(harness.all(Role::Row)[0].center());
    wait(harness, |gui| gui.browse.details.value.is_some());
    picture(harness, &format!("{size}-details"));
    assert_clear(harness, &format!("{size}: the details"));
    harness.app.tracks.pane = false;
    for dialog in dialogs::ALL {
        harness.app.shared.send(Box::new(move |_, ui| ui.open_dialog(dialog)));
        harness.frame();
        harness.advance(Duration::from_secs(1));
        assert_clear(harness, &format!("{size}: the dialog {dialog}"));
        harness.app.shared.send(Box::new(move |_, ui| ui.close_dialog(dialog)));
        harness.frame();
        harness.advance(Duration::from_secs(1));
    }
}

/// Close turns red under the pointer, with a cross that can be read.
#[test]
fn the_buttons_wear_every_theme() {
    let (_, mut harness) = start_own();
    let all: Value = serde_json::from_str(THEMES).unwrap();
    let pixel = |harness: &Harness<Gui>| {
        let shot = harness.snapshot();
        shot.pixels[(3 * shot.width + shot.width - 4) as usize] & 0x00ff_ffff
    };
    for theme in all["themes"].as_array().unwrap() {
        wear(&mut harness, theme);
        harness.leave();
        harness.advance(Duration::from_secs(1));
        let before = pixel(&harness);
        harness.move_to((1180.0, 16.0));
        harness.settle();
        harness.advance(Duration::from_secs(1));
        picture(&harness, &format!("own-bar-red-{}", theme["name"].as_str().unwrap()));
        let red = crate::theme::written(harness.ctx.theme().danger_hover);
        assert_eq!(format!("#{:06x}", pixel(&harness)), red, "{}", theme["name"]);
        assert_ne!(pixel(&harness), before);
    }
}
