//! What is asked for while the answer to something else is on its way, and lists that change below what is chosen.

use super::features::{answer, until, until_called};
use super::*;
use crate::args;
use crate::state::model::Model;
use crate::state::shared::Undo;
use crate::state::sorting::{Order, SortKey};

/// Runs `task` in the next frame, as the answers of Tarab are.
pub fn run(harness: &mut Harness<Gui>, task: impl FnOnce(&mut Model, &mut cpui::Ui<'_>) + Send + 'static) {
    harness.app.shared.send(Box::new(task));
    harness.frame();
}

fn hold(client: &Fake, line: &str) {
    *client.held.lock().unwrap() = Some(line.into());
}

fn go_on(client: &Fake) {
    *client.held.lock().unwrap() = None;
}

fn row(index: usize, title: &str) -> Value {
    json!({"index": index, "label": format!("A - {title}"), "artist": "A", "title": title,
           "file": format!("{title}.mp3"), "duration": 60})
}

fn select(harness: &mut Harness<Gui>, rows: &[usize]) {
    harness.app.browse.selection = rows.iter().copied().collect();
    harness.settle();
}

/// Tarab keeps no earlier version then, so Undo would take back what was changed before.
#[test]
fn what_changed_nothing_cannot_be_undone() {
    let (client, mut harness) = start();
    harness.app.shared.undo = Some(Undo::Playlists(vec!["Other".into()]));
    answer(&client, "dedupe", json!({"Mix": {"before": 3, "after": 3, "removed": 0}}));
    harness.click(Role::Button, "More");
    harness.click(Role::MenuItem, "Remove duplicates");
    until(&mut harness, "Mix has no duplicates");
    assert!(harness.find(Role::Button, "Undo").is_none());
    assert_eq!(harness.app.shared.undo, Some(Undo::Playlists(vec!["Other".into()])), "that of before");

    answer(&client, "merge", json!({"results": {"Mix": {"added": 0, "skipped": 2, "total": 3}}}));
    let merge = crate::state::playlists::Merge { playlists: args!["Other"], keep_duplicates: false };
    run(&mut harness, move |model, ui| model.shared.merge_playlists(ui, "Mix", &merge));
    until(&mut harness, "All songs are in Mix already");
    assert!(harness.find(Role::Button, "Undo").is_none());

    wait(&mut harness, idle);
    calls(&client);
    harness.app.browse.set_order(Order { key: SortKey::Artist, reversed: false });
    run(&mut harness, |model, ui| model.browse.save_order(ui, &mut model.shared));
    until(&mut harness, "Mix is in this order already");
    assert!(calls(&client).is_empty());
}

/// The positions of the first move are not known yet.
#[test]
fn a_song_is_not_moved_by_a_position_that_it_had() {
    let (client, mut harness) = start();
    select(&mut harness, &[0]);
    run(&mut harness, |model, ui| {
        model.shared.stale = true;
        model.browse.move_selected(ui, &mut model.shared, 2);
    });
    wait(&mut harness, idle);
    assert!(calls(&client).is_empty());
    run(&mut harness, |model, ui| model.browse.move_selected(ui, &mut model.shared, 2));
    assert_eq!(until_called(&client, &mut harness, "playlist move"), ["playlist move --to=2 -- Mix 1"]);
}

#[test]
fn a_late_move_or_removal_selects_nothing_in_another_list() {
    for (line, before) in [("playlist move --to=2 -- Mix 1", 0), ("playlist drop -- Mix 1", 1)] {
        let (client, mut harness) = start();
        hold(&client, line);
        select(&mut harness, &[0]);
        run(&mut harness, move |model, ui| match before {
            0 => model.browse.move_selected(ui, &mut model.shared, 2),
            _ => model.browse.remove(ui, &mut model.shared),
        });
        draw_until(&mut harness, "it waits", |_| *client.waits.lock().unwrap() > 0);
        run(&mut harness, |model, ui| model.open(ui, Source::Playlist("Other".into())));
        draw_until(&mut harness, "the other list", |harness| harness.app.browse.shown().len() == 3);
        let chosen: Vec<usize> = (2..2 + before).collect();
        select(&mut harness, &chosen);
        go_on(&client);
        wait(&mut harness, idle);
        assert!(harness.app.browse.selection.iter().eq(&chosen), "{line}");
    }
}

#[test]
fn back_selects_the_same_songs_wherever_they_are_now() {
    let (client, mut harness) = start();
    select(&mut harness, &[1]);
    harness.click(Role::Link, "Home");
    harness.settle();
    answer(&client, "list -- Mix", json!([row(1, "Two"), row(2, "New"), row(3, "One")]));
    harness.shortcut(cpui::Shortcut::parse("alt-left").unwrap());
    wait(&mut harness, |gui| idle(gui) && gui.browse.shown().first().is_some_and(|it| it.title == "Two"));
    assert!(harness.app.browse.selection.iter().eq([&0]));
}

#[test]
fn a_renamed_playlist_keeps_its_order_and_an_undone_name_goes_everywhere() {
    let (client, mut harness) = start();
    let by_title = Order { key: SortKey::Title, reversed: true };
    harness.app.browse.set_order(by_title);
    run(&mut harness, |model, _| model.shared.renamed.push(("Mix".into(), "New".into())));
    harness.frame();
    assert_eq!(harness.app.browse.orders.get("playlist:New"), Some(&by_title));
    assert!(!harness.app.browse.orders.contains_key("playlist:Mix"));

    answer(&client, "undo -- New", json!({"playlist": "Mix"}));
    run(&mut harness, |model, ui| model.shared.undo_in(ui, vec!["New".into()], "Redo"));
    until(&mut harness, "Undid the last change of Mix");
    harness.settle();
    assert_eq!(harness.app.browse.orders.get("playlist:Mix"), Some(&by_title));
}

/// The first one is not lost, and its button does not become that of another.
#[test]
fn a_question_waits_until_the_one_before_is_answered() {
    let (_, mut harness) = start();
    run(&mut harness, |model, ui| {
        for name in ["first", "second"] {
            model.shared.ask(ui, format!("The {name} question?"), "", name, move |model, _| {
                model.shared.renamed.push((name.into(), name.into()));
            });
        }
    });
    harness.settle();
    assert!(harness.find(Role::Button, "first").is_some() && harness.find(Role::Button, "second").is_none());
    harness.click(Role::Button, "Cancel");
    harness.advance(Duration::from_secs(1));
    assert!(harness.find(Role::Button, "second").is_some());
    harness.click(Role::Button, "second");
    harness.advance(Duration::from_secs(1));
    assert!(harness.find(Role::Button, "second").is_none());
}

/// The server knows no job yet when the button is pressed.
#[test]
fn what_has_just_begun_can_be_cancelled() {
    let (client, mut harness) = start();
    super::suggestions::hold(&client);
    run(&mut harness, |model, ui| {
        let number = model.shared.start(ui, "Work", args!["sync"], |_, _, _| {});
        model.shared.cancel(ui, number);
    });
    draw_until(&mut harness, "it is cancelled", |_| *client.cancels.lock().unwrap() == 1);
}

#[test]
fn a_job_that_could_not_be_cancelled_can_be_cancelled_again() {
    let (client, mut harness) = start();
    super::suggestions::hold(&client);
    run(&mut harness, |model, ui| {
        model.shared.start(ui, "Work", args!["sync"], |_, _, _| {});
    });
    draw_until(&mut harness, "it runs", |harness| harness.app.shared.jobs.all()[0].entry.is_some());
    *client.refuses.lock().unwrap() = Some("Not now".into());
    run(&mut harness, |model, ui| model.shared.cancel(ui, 1));
    draw_until(&mut harness, "the error", |harness| shows(harness, "Not now"));
    assert!(harness.app.shared.jobs.all()[0].can_cancel());
}

#[test]
fn after_the_server_was_gone_everything_is_read_again() {
    use crate::state::client::Event;
    for events in [vec![Event::Lost("gone".into()), Event::Connected], vec![Event::Missed]] {
        let (client, mut harness) = start();
        harness.app.model.show_setting("gui.theme");
        draw_until(&mut harness, "the themes", |_| *client.themes_read.lock().unwrap() > 0);
        harness.settle();
        let before = *client.themes_read.lock().unwrap();
        run(&mut harness, |model, ui| events.into_iter().for_each(|event| model.event(ui, event)));
        draw_until(&mut harness, "the themes again", |_| *client.themes_read.lock().unwrap() > before);
    }
}

#[test]
fn all_words_are_shown_also_before_the_first_query() {
    let (_, mut harness) = start();
    filter_by(&mut harness, "x");
    harness.click(Role::Button, "Show all words");
    assert_eq!(harness.app.page, Page::Query);
    until(&mut harness, "Every song in the library");
}

#[test]
fn a_filter_is_used_only_when_it_is_whole() {
    let (client, mut harness) = start();
    harness.click(Role::Button, "Filter");
    harness.settle();
    harness.click(Role::TextInput, "Filter");
    harness.type_text("genre:");
    harness.settle();
    assert_eq!(harness.app.browse.filter.count(), 0);
    harness.click(Role::CheckBox, "In no playlist");
    wait(&mut harness, idle);
    assert_eq!(harness.app.browse.applied_filter, "playlist=\"\"");
    assert_eq!(harness.app.browse.filter.typed.as_deref(), Some("genre:"), "it is still there");
    drop(client);
}
