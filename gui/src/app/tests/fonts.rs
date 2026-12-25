//! The fonts of the user: choosing one, the start that it needs, and room for words in any of them.

use super::changed_meanwhile::run;
use super::features::{answer, until, until_called};
use super::gallery::{full_window_with, look_at_the_rest};
use super::settings::options;
use super::suggestions::hold;
use super::*;
use crate::fonts::{Fonts, Worn};
use crate::state::fonts::{asked, at_start};
use cpui::Key;

const LONG: Duration = Duration::from_secs(20);
const USUAL_LETTERS: &str = "Arabic and Japanese letters come from the usual fonts.";

/// `musicctl theme list` with these fonts.
fn listing(font: &str, title_font: &str, problems: Value) -> Value {
    let mut all: Value = serde_json::from_str(THEMES).unwrap();
    all["fonts"] = json!({"font": font, "title_font": title_font, "problems": problems});
    all
}

fn says(client: &Fake, harness: &mut Harness<Gui>, all: Value) {
    answer(client, "theme list", all);
    harness.app.themes.list.reload();
    wait(harness, |gui| !gui.themes.list.loading && !gui.themes.list.is_new());
    calls(client);
}

/// More fonts than fit in a list without a field for words.
fn many_fonts(all: &mut Value) {
    let settings = all["settings"].as_array_mut().unwrap();
    let fonts = settings.iter_mut().find(|it| it["key"] == "gui.font").unwrap();
    let fonts = fonts["choices"].as_array_mut().unwrap();
    for i in 0..20 {
        let mut one = fonts[1].clone();
        (one["value"], one["label"]) = (format!("Serif {i}").into(), format!("Serif {i}").into());
        fonts.push(one);
    }
}

/// The page with the fonts, where `font` is chosen.
fn open_fonts(client: &Fake, harness: &mut Harness<Gui>, font: &str) {
    let mut all = options(&[("gui.font", font.into())]);
    many_fonts(&mut all);
    answer(client, "config options", all);
    harness.app.shared.options.reload();
    harness.app.model.show_setting("gui.font");
    wait(harness, |gui| !gui.shared.options.loading && !gui.shared.options.is_new());
    let is_there = |harness: &Harness<Gui>| harness.find(Role::ComboBox, "Font of titles").is_some();
    draw_until(harness, "the fonts", is_there);
    calls(client);
}

fn wants_restart(harness: &Harness<Gui>) -> bool {
    harness.find(Role::Button, "Restart now").is_some()
}

#[test]
fn a_font_is_found_by_typing_and_then_the_page_offers_the_start_that_it_needs() {
    let (client, mut harness) = start();
    open_fonts(&client, &mut harness, "");
    assert!(!wants_restart(&harness));
    harness.click(Role::ComboBox, "Font");
    harness.settle();
    harness.type_text("c05");
    draw_until(&mut harness, "the only one", |harness| harness.all(Role::ListBoxOption).len() == 1);
    let mut all = options(&[("gui.font", "C059".into())]);
    many_fonts(&mut all);
    answer(&client, "config options", all);
    answer(&client, "theme list", listing("C059", "", json!({})));
    harness.key(Key::Enter);
    let lines = until_called(&client, &mut harness, "config set");
    assert_eq!(lines, [r#"config set -- gui.font "C059""#]);
    draw_until(&mut harness, "the start", wants_restart);
    until(
        &mut harness,
        if is_installed("C059") { USUAL_LETTERS } else { "The font “C059” is not installed." },
    );
    picture(&harness, "fonts-chosen");
}

fn is_installed(font: &str) -> bool {
    cpui::FontSpec::Name(font.to_owned()).check().is_ok()
}

/// Any font of this computer, if it has one.
fn installed() -> Option<String> {
    ["DejaVu Sans", "Liberation Sans", "Arial"].into_iter().find(|name| is_installed(name)).map(str::to_owned)
}

#[test]
fn a_font_is_shown_before_the_gui_has_it() {
    let (client, mut harness) = start();
    let seen = |harness: &Harness<Gui>| harness.find(Role::Image, "Font: how it looks").is_some();
    if let Some(font) = installed() {
        open_fonts(&client, &mut harness, &font);
        draw_until(&mut harness, "the sample", seen);
    }
    open_fonts(&client, &mut harness, "No such font 9f3a");
    until(&mut harness, "The font “No such font 9f3a” is not installed.");
}

#[test]
fn restarting_keeps_the_music_and_asks_nothing() {
    let (client, mut harness) = start();
    super::play(&client, &mut harness, "Song.mp3", 1.0);
    client.own_player(Some("mpv"));
    open_fonts(&client, &mut harness, "C059");
    says(&client, &mut harness, listing("C059", "", json!({})));
    harness.settle();
    let mut closed = harness.click(Role::Button, "Restart now").close_window;
    draw_until(&mut harness, "the end", |harness| {
        closed |= harness.output().close_window;
        closed
    });
    assert!(harness.app.again.get());
    assert_eq!(calls(&client), ["own nothing"]);
    assert_eq!(harness.app.window.state.left_playing.as_deref(), Some("mpv"));
    assert_eq!(harness.app.window.state.fonts.font, "C059", "the next start has it");
}

/// As when it closes: a number that is refused holds it.
#[test]
fn restarting_loses_nothing_that_was_typed() {
    let (client, mut harness) = start();
    harness.app.model.settings.drafts.numbers.change("phone.port", 99, false);
    let refused = json!({"ok": false, "error": {"type": "UsageError", "message": "too small", "exit_code": 2}, "meta": {}});
    client.answers.lock().unwrap().insert(0, ("config set".into(), refused));
    harness.app.shared.send(Box::new(|_, ui| ui.trigger(crate::nav::Command::Restart)));
    harness.frame();
    until(&mut harness, "too small");
    assert!(!harness.app.again.get());
}

/// The same is asked as before an update, and the answer is waited for.
#[test]
fn restarting_asks_before_words_or_work_are_lost() {
    let (client, mut harness) = start();
    open_fonts(&client, &mut harness, "C059");
    says(&client, &mut harness, listing("C059", "", json!({})));
    harness.settle();
    harness.app.model.settings.drafts.texts.insert("paths.songs".into(), "/new".into());
    hold(&client);
    *client.is_own.lock().unwrap() = true;
    run(&mut harness, |model, ui| model.shared.run(ui, "Sync everything", crate::args!["sync"]));
    draw_until(&mut harness, "it runs", |harness| harness.app.shared.jobs.running() == 1);
    assert!(!harness.click(Role::Button, "Restart now").close_window);
    until(&mut harness, "this is lost: what is typed in Settings.");
    until(&mut harness, "Still running: Sync everything.");
    picture(&harness, "fonts-restart-asks");
    assert!(!harness.app.again.get());
    let mut closed = harness.click(Role::Button, "Restart anyway").close_window;
    draw_until(&mut harness, "the end", |harness| {
        closed |= harness.output().close_window;
        closed
    });
    assert!(harness.app.again.get());
}

#[test]
fn a_font_that_is_gone_is_said_on_the_page() {
    let (client, mut harness) = start();
    open_fonts(&client, &mut harness, "Gone");
    let why = "The font “Gone” is not installed. The usual one is on instead.";
    says(&client, &mut harness, listing("", "", json!({"font": why})));
    until(&mut harness, why);
    assert!(!wants_restart(&harness), "that would change nothing");
}

#[test]
fn the_usual_look_brings_the_usual_font_with_the_next_start() {
    let (client, mut harness) = start();
    let chosen: Fonts = serde_json::from_value(json!({"font": "C059"})).unwrap();
    harness.app.shared.opened.fonts = Worn::of(&chosen);
    harness.shortcut(cpui::Shortcut::parse("mod-shift-t").unwrap());
    assert_eq!(until_called(&client, &mut harness, "theme use"), ["theme use --usual-fonts -- musicctl"]);
    until(&mut harness, "The usual font comes with the next start of the GUI");
    assert!(wants_restart(&harness));
}

#[test]
fn the_start_asks_musicctl_only_when_the_settings_were_changed() {
    let fake = Arc::new(Fake::default());
    answer(&fake, "theme list", listing("Asked", "", json!({})));
    let client: Arc<dyn Client> = fake.clone();
    let known: Fonts =
        serde_json::from_value(json!({"font": "Known", "settings": "/no/such/file", "stamp": "0"})).unwrap();
    assert_eq!(at_start(&client, &known, false).font, "Known");
    assert_eq!(*fake.themes_read.lock().unwrap(), 0);
    assert_eq!(at_start(&client, &known, true).font, "Asked", "another file of settings");
    let old = Fonts::default();
    assert_eq!(at_start(&client, &old, false).font, "Asked");
    *fake.held.lock().unwrap() = Some("theme list".into());
    assert_eq!(asked(&client, Duration::from_millis(20)), None, "it starts all the same");
    *fake.held.lock().unwrap() = None;
    assert!(asked(&client, LONG).is_some());
}

/// `MUSICCTL_PICTURES=FOLDER MUSICCTL_FONTS=name,name cargo test in_these_fonts` makes the pictures.
#[test]
fn every_page_can_be_looked_at_in_these_fonts() {
    let wanted = std::env::var("MUSICCTL_FONTS").unwrap_or_default();
    for name in wanted.split(',').filter(|name| !name.is_empty()) {
        let own: Fonts = serde_json::from_value(json!({"font": name, "title_font": name})).unwrap();
        assert!(Worn::of(&own).problem(&own, "font").is_none(), "{name}");
        let setup = usual().fonts(theme::fonts(&own));
        let (client, mut harness) = full_window_with(setup);
        names_of_the_world(&client, &mut harness);
        for (size, large, kind) in [
            ((1200, 760), 1.0, "usual"),
            ((900, 480), 1.0, "small"),
            ((1200, 760), 1.6, "large"),
            ((1200, 760), 1.0, "dark"),
        ] {
            if kind == "dark" {
                harness.ctx.set_theme(theme::dark(Tint::default()));
            }
            harness.resize(size.0, size.1);
            harness.ctx.set_system_text_scale(large);
            let name = format!("{}-{kind}", name.replace(' ', "_"));
            super::any_font::walk(&mut harness, |harness, page| picture(harness, &format!("{name}-{page}")));
            look_at_the_rest(&mut harness, &name);
        }
    }
}

/// Playlists and songs with Latin, Arabic and Japanese names.
fn names_of_the_world(client: &Fake, harness: &mut Harness<Gui>) {
    let names = ["The long way home on a rainy evening", "موسيقى الليل الطويل", "夜に駆ける日曜日の音楽"];
    let lists: Vec<_> = names.iter().map(|name| json!({"name": name, "tracks": 3})).collect();
    let song = |i: usize| {
        let name = names[i % 3];
        json!({"index": i + 1, "label": format!("{name} - {name}"), "artist": name, "title": name, "album": name,
               "file": format!("{i}.mp3"), "duration": 185, "genre": "Jazz"})
    };
    answer(client, "list", lists.into());
    answer(client, "list ", (0..9).map(song).collect());
    harness.app.shared.playlists.reload();
    harness.app.shared.stale = true;
    harness.settle();
}
