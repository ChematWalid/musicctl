//! What was changed elsewhere is there at once on every page, and a change that takes long says so.

use super::features::{answer, until, until_called};
use super::fetch_lyrics::{two, wordless};
use super::*;
use crate::state::patience::PATIENCE;

const WORKING: &str = "Working on it…";

/// The config file was edited by hand, or files were copied into the folder: no run of musicctl tells of it.
#[test]
fn what_changed_without_a_run_is_read_again_where_it_is_shown() {
    for (page, read) in [(Page::Smart, "smart list"), (Page::Services, "players"), (Page::Stats, "stats")] {
        let (client, mut harness) = start();
        harness.app.page = page;
        if page == Page::Services {
            harness.settle();
            harness.click(Role::Tab, "Players");
        }
        until_called(&client, &mut harness, read);
        client.say(json!({"type": "library", "playlists": null}));
        until_called(&client, &mut harness, read);
    }
}

fn is_off(setting: &crate::state::options::Setting) -> bool {
    setting.key == "sync.sync_delete" && setting.value == json!(false)
}

#[test]
fn a_setting_that_was_edited_in_the_file_is_shown() {
    let (client, mut harness) = start();
    harness.app.page = Page::Settings;
    wait(&mut harness, |gui| gui.shared.options.value.is_some() && !gui.shared.options.loading);
    let off = |gui: &Gui| gui.shared.options.value.as_ref().unwrap().settings.iter().any(is_off);
    assert!(!off(&harness.app));
    let changed = settings::options(&[("sync.sync_delete", json!(false))]);
    answer(&client, "config options", changed);
    client.say(json!({"type": "library", "playlists": null}));
    wait(&mut harness, off);
}

#[test]
fn lyrics_that_came_from_elsewhere_are_shown_while_the_song_plays() {
    let (client, mut harness) = wordless();
    answer(&client, "show", two(&["Some words", "And more"]));
    client.say(json!({"type": "library", "playlists": null}));
    until(&mut harness, "And more");
}

#[test]
fn a_change_that_takes_long_says_so_and_a_quick_one_does_not() {
    for width in [1200, 700] {
        let (client, mut harness) = start();
        harness.resize(width, 760);
        *client.held.lock().unwrap() = Some("shuffle -- Mix".into());
        harness.app.shared.send(Box::new(|model, ui| model.shared.shuffle_playlist(ui, "Mix")));
        draw_until(&mut harness, "the change", |harness| harness.app.shared.editing);
        harness.frame();
        assert!(!shows(&harness, WORKING), "it may end at once");
        harness.advance(PATIENCE);
        harness.frame();
        harness.frame();
        assert!(shows(&harness, WORKING), "{width}");
        picture(&harness, &format!("slow-change-{width}"));
        *client.held.lock().unwrap() = None;
        wait(&mut harness, idle);
        assert!(!shows(&harness, WORKING), "{width}: it has ended");
    }
}

/// Holds "shuffle" until it takes long, in a window of this size.
fn slow_shuffle((width, height): (u32, u32)) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    harness.resize(width, height);
    *client.held.lock().unwrap() = Some("shuffle -- Mix".into());
    harness.app.shared.send(Box::new(|model, ui| model.shared.shuffle_playlist(ui, "Mix")));
    draw_until(&mut harness, "the change", |harness| harness.app.shared.editing);
    harness.frame();
    harness.advance(PATIENCE);
    harness.frame();
    harness.frame();
    (client, harness)
}

#[test]
fn a_slow_change_is_cancelled_and_the_gui_says_that_nothing_was_changed() {
    for size in [(1200, 760), (900, 480)] {
        let (_, mut harness) = slow_shuffle(size);
        picture(&harness, &format!("slow-change-to-cancel-{}", size.0));
        harness.click(Role::Button, "Cancel the change");
        wait(&mut harness, idle);
        assert!(shows(&harness, "Cancelled. Nothing was changed."), "{size:?}");
        assert!(!shows(&harness, "Shuffled Mix") && harness.app.shared.undo.is_none(), "{size:?}");
        assert!(!harness.app.error.is_shown(), "{size:?}: nothing went wrong");
    }
}

#[test]
fn a_change_that_could_not_be_cancelled_any_more_says_that_it_is_made() {
    let (client, mut harness) = slow_shuffle((1200, 760));
    *client.too_late.lock().unwrap() = true;
    harness.click(Role::Button, "Cancel the change");
    wait(&mut harness, idle);
    assert!(shows(&harness, "It was too late to cancel") && shows(&harness, "Shuffled Mix"));
    assert!(harness.app.shared.undo.is_some());
    picture(&harness, "too-late-to-cancel");
}

#[test]
fn the_narrow_sidebar_also_says_that_a_change_is_cancelled() {
    let (client, mut harness) = slow_shuffle((700, 760));
    *client.slow_to_cancel.lock().unwrap() = true;
    harness.click(Role::Button, "Cancel the change");
    draw_until(&mut harness, "that it is asked", |harness| shows(harness, "Cancelling…"));
    assert!(!shows(&harness, WORKING));
    *client.slow_to_cancel.lock().unwrap() = false;
    wait(&mut harness, idle);
}
