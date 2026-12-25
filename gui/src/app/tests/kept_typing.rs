//! What is typed while musicctl answers stays, and what is chosen stays on what it was chosen for.

use cpui::Key;

use super::changed_meanwhile::run;
use super::features::{answer, until, until_called};
use super::*;
use crate::state::smart::Rule;
use crate::state::window::WindowState;

fn rule(name: &str, played_min: u32) -> Rule {
    serde_json::from_value(json!({"name": name, "played_min": played_min})).unwrap()
}

/// Saves the rule in the editor, does `meanwhile`, and waits for the answer.
fn save_rule(client: &Fake, harness: &mut Harness<Gui>, meanwhile: impl FnOnce(&mut Gui)) {
    answer(client, "smart save", json!({"name": "Mine"}));
    harness.app.model.smart.write(rule("Mine", 3), false);
    let line = format!("smart save --rule={} -- Mine", rule("Mine", 3).json());
    *client.held.lock().unwrap() = Some(line);
    run(harness, |model, ui| {
        let draft = model.smart.draft.take().unwrap();
        model.shared.save_smart(ui, &draft);
        model.smart.draft = Some(draft);
    });
    draw_until(harness, "it waits", |_| *client.waits.lock().unwrap() > 0);
    meanwhile(&mut harness.app);
    *client.held.lock().unwrap() = None;
    wait(harness, |gui| idle(gui) && gui.shared.jobs.running() == 0);
}

#[test]
fn what_is_changed_in_a_rule_while_it_is_saved_stays() {
    let (client, mut harness) = start();
    save_rule(&client, &mut harness, |_| {});
    assert!(harness.app.model.smart.draft.is_none(), "it is closed when nothing was changed");

    save_rule(&client, &mut harness, |gui| gui.model.smart.draft.as_mut().unwrap().rule = rule("Mine", 9));
    let draft = harness.app.model.smart.draft.take().unwrap();
    assert_eq!(draft.rule.json(), rule("Mine", 9).json());
    assert!(draft.unsaved().is_some());

    save_rule(&client, &mut harness, |gui| gui.model.smart.write(rule("Other", 5), true));
    assert_eq!(harness.app.model.smart.draft.as_ref().unwrap().rule.name, "Other");
}

#[test]
fn what_is_typed_in_a_setting_while_it_is_saved_stays() {
    let (client, mut harness) = start();
    harness.app.shared.options.reload();
    harness.resize(1200, 4000);
    harness.click(Role::Link, "Settings");
    super::settings::open_group(&mut harness, "Accounts");
    let field = "Last.fm user name";
    harness.click(Role::TextInput, field);
    harness.type_text("jun");
    *client.held.lock().unwrap() = Some("config set -- lastfm.user \"jun\"".into());
    harness.key(Key::Enter);
    draw_until(&mut harness, "it waits", |_| *client.waits.lock().unwrap() > 0);
    harness.type_text("o");
    harness.frame();
    *client.held.lock().unwrap() = None;
    wait(&mut harness, |gui| idle(gui) && !gui.shared.options.loading);
    assert_eq!(harness.get(Role::TextInput, field).node.value(), Some("juno"));
    harness.key(Key::Enter);
    let lines = until_called(&client, &mut harness, "config set");
    assert!(lines.contains(&"config set -- lastfm.user \"juno\"".to_owned()), "{lines:?}");
    wait(&mut harness, |gui| !gui.model.settings.drafts.texts.contains_key("lastfm.user"));
}

#[test]
fn an_example_gives_back_what_was_typed() {
    let (_, mut harness) = start();
    open_tool(&mut harness, "Query");
    let shown = |harness: &Harness<Gui>| {
        let all = harness.all(Role::MultilineTextInput);
        all[0].node.value().unwrap_or_default().to_owned()
    };
    harness.click(Role::MultilineTextInput, "Query");
    harness.type_text("search mine");
    harness.settle();
    harness.click(Role::Button, "Write it: Makes a new playlist");
    harness.settle();
    assert!(shown(&harness).starts_with("playlist create"));
    harness.click(Role::Button, "Back to what I typed");
    harness.settle();
    assert_eq!(shown(&harness), "search mine");
    assert!(harness.find(Role::Button, "Back to what I typed").is_none());
}

#[test]
fn a_query_that_finds_nothing_says_so() {
    let (client, mut harness) = start();
    answer(&client, "query -- search", json!({"tracks": [], "actions": []}));
    open_tool(&mut harness, "Query");
    harness.click(Role::MultilineTextInput, "Query");
    harness.type_text("search nothing");
    harness.settle();
    harness.click(Role::Button, "Run");
    until(&mut harness, "Nothing matches this query");
}

#[test]
fn selected_suggestions_stay_selected_when_another_comes_back() {
    let (client, mut harness) = super::suggestions::discover();
    let songs = |titles: &[&str]| {
        let song = |title: &&str| json!({"artist": "New", "title": title, "url": format!("https://youtu.be/{title}"), "seed": ""});
        json!({"recommendations": titles.iter().map(song).collect::<Vec<_>>()})
    };
    let show = |harness: &mut Harness<Gui>, titles: &[&str]| {
        answer(&client, "recommend last", songs(titles));
        harness.app.suggestions.reload();
        until(harness, titles[0]);
        harness.settle();
    };
    show(&mut harness, &["Beta", "Gamma"]);
    let rows = harness.all(Role::Row);
    harness.click_at(rows[1].center());
    harness.settle();
    show(&mut harness, &["Alpha", "Beta", "Gamma"]);
    let rows = harness.all(Role::Row);
    let marked: Vec<_> = rows.iter().map(|row| row.node.is_selected() == Some(true)).collect();
    assert_eq!(marked, [false, false, true]);
}

#[test]
fn another_order_of_the_artists_marks_none_of_them() {
    let (client, mut harness) = start();
    let artist = |name: &str| json!({"name": name, "tracks": 1, "albums": 1, "plays": 1, "file": "One.mp3"});
    answer(&client, "artists", json!([artist("Ann"), artist("Bob"), artist("Cid")]));
    harness.app.page = Page::Artists;
    until(&mut harness, "Bob");
    harness.settle();
    let row = harness.all(Role::Row)[1].rect();
    harness.click_at((row.right() - 30.0, row.y + row.h / 2.0));
    harness.settle();
    let is_marked = |harness: &Harness<Gui>| {
        harness.all(Role::Row).iter().any(|row| row.node.is_selected() == Some(true))
    };
    assert!(is_marked(&harness));
    harness.click(Role::ComboBox, "Sort by");
    harness.settle();
    harness.click(Role::ListBoxOption, "Most played");
    wait(&mut harness, idle);
    assert!(!is_marked(&harness));
}

#[test]
fn closing_asks_before_it_ends_what_runs() {
    let (client, mut harness) = start();
    super::suggestions::hold(&client);
    run(&mut harness, |model, ui| model.shared.run(ui, "Sync everything", crate::args!["sync"]));
    draw_until(&mut harness, "it runs", |harness| harness.app.shared.jobs.running() == 1);
    let close = |harness: &mut Harness<Gui>| {
        let closes = harness.app.close_requested(WindowId::MAIN);
        harness.frame();
        harness.advance(Duration::from_secs(1));
        closes
    };
    *client.is_own.lock().unwrap() = true;
    assert!(!close(&mut harness));
    assert!(harness.find(Role::Button, "Close anyway").is_some());
    picture(&harness, "closing");
    harness.click(Role::Button, "Cancel");
    harness.advance(Duration::from_secs(1));
    assert!(!close(&mut harness), "it asks again");
    harness.click(Role::Button, "Close anyway");
    let mut closed = harness.output().close_window;
    for _ in 0..5 {
        closed |= harness.frame().close_window;
    }
    assert!(closed);
    *client.is_own.lock().unwrap() = false;
    let other = start();
    assert!(other.1.app.shared.jobs.running() == 0);
}

#[test]
fn a_running_job_of_a_server_that_goes_on_does_not_hold_the_window() {
    let (client, mut harness) = start();
    super::suggestions::hold(&client);
    run(&mut harness, |model, ui| model.shared.run(ui, "Sync everything", crate::args!["sync"]));
    assert!(harness.app.close_requested(WindowId::MAIN));
}

#[test]
fn a_state_that_cannot_be_kept_is_told_once() {
    let (path, _, mut harness) = super::basics::restart("full-disk", &json!({"page": "stats"}));
    let folder = path.parent().unwrap();
    std::fs::remove_dir_all(folder).unwrap();
    std::fs::write(folder, "a file in its place").unwrap();
    for width in [250.0, 260.0] {
        let state: &mut WindowState = &mut harness.app.window.state;
        state.sidebar.resize(width);
        harness.advance(Duration::from_secs(2));
        harness.frame();
        if width < 255.0 {
            assert!(shows(&harness, "The GUI cannot remember how you left it"));
            harness.app.error = Notice::new("error");
        } else {
            assert!(!harness.app.error.is_shown(), "it is told again");
        }
    }
    std::fs::remove_file(folder).unwrap();
}
