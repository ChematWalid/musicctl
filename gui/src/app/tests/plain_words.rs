//! What is on the screen is true, is all there with large text, and has a name of its own for a screen reader.

use super::features::{answer, until};
use super::player::report;
use super::*;
use crate::state::playlists::{IMPORT, Import};

#[test]
fn an_import_says_whether_it_adds_or_replaces() {
    let (_, mut harness) = start();
    super::changed_meanwhile::run(&mut harness, |model, ui| {
        model.forms.import =
            Import { files: vec!["/tmp/Mix.m3u".into()], name: "Mix".into(), ..Import::default() };
        ui.open_dialog(IMPORT);
    });
    harness.settle();
    assert!(shows(&harness, "This playlist exists: the songs are added to it."));
    harness.click(Role::CheckBox, "Replace what is in the playlist now");
    harness.settle();
    assert!(shows(&harness, "This playlist exists: its songs are replaced."));
}

#[test]
fn each_heart_of_a_list_names_its_song() {
    let (client, mut harness) = start();
    answer(&client, "liked", json!({"playlist": "Liked", "files": ["One.mp3", "Two.mp3"]}));
    harness.app.shared.likes.reload();
    let name = "Remove from Liked: Two";
    let has =
        |harness: &Harness<Gui>, name| harness.all(Role::Button).iter().any(|it| it.name() == Some(name));
    draw_until(&mut harness, name, |harness| has(harness, name));
    assert!(has(&harness, "Remove from Liked: One"));
}

/// The buttons, the line below them, and both sides.
#[test]
fn nothing_in_the_player_bar_covers_the_other_with_large_text() {
    let (client, mut harness) = start();
    let source = json!({"kind": "playlist", "name": "Mix"});
    report(
        &client,
        &mut harness,
        json!({"title": "One", "file": "One.mp3", "artist": "A", "source": source}),
    );
    for width in [size::WINDOW_MIN.0, 1000.0, 1200.0] {
        for scale in [1.0, 1.3, 1.6, 2.0] {
            harness.resize(width, 760.0);
            harness.ctx.set_system_text_scale(scale);
            harness.settle();
            let of = |role, name: &str| harness.get(role, name).rect();
            let all = harness.all(Role::Button);
            let pause = all.iter().rfind(|it| it.name() == Some("Pause")).unwrap().rect();
            let next = of(Role::Button, "Up next");
            let (seek, mute) = (of(Role::Slider, "Position"), of(Role::Button, "Mute"));
            let what = format!("{width} at {scale}");
            assert!(pause.bottom() <= seek.y + seek.h / 2.0 - 6.0, "{what}: {pause:?} is on {seek:?}");
            assert!(seek.right() <= next.x && next.right() <= mute.x, "{what}: {seek:?} {next:?} {mute:?}");
            assert!(of(Role::Slider, "Volume").right() <= width, "{what}");
            if let Some(from) = harness.find(Role::Link, "Open Mix") {
                assert!(from.rect().bottom() <= 760.0 && from.rect().h >= size::HIT_LINE, "{what}: {from:?}");
            }
        }
    }
    picture(&harness, "large-player-bar");
}

/// Two rows in the menu, and nothing is downloaded for a song that is there.
#[test]
fn a_suggestion_that_the_library_has_is_only_added() {
    let (_, mut harness) = super::suggestions::discover();
    let rows = harness.all(Role::Row);
    harness.secondary_click_at(rows[2].center());
    harness.settle();
    assert!(harness.find(Role::MenuItem, "Add to").is_some());
    assert!(harness.find(Role::MenuItem, "Download and add to").is_none());
}

#[test]
fn playlists_that_could_not_be_read_can_be_read_again() {
    let (client, mut harness) = start();
    let error = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "MusicctlError", "message": "The disk is slow", "exit_code": 1}});
    client.answers.lock().unwrap().insert(0, ("list".into(), error));
    harness.app.shared.playlists = crate::state::loaded::Loaded::default();
    harness.app.shared.stale = true;
    let again = "Read playlists again";
    draw_until(&mut harness, again, |harness| harness.find(Role::Button, again).is_some());
    client.answers.lock().unwrap().remove(0);
    harness.click(Role::Button, again);
    draw_until(&mut harness, "Mix", |harness| harness.find(Role::Link, "Mix").is_some());
    assert!(harness.find(Role::Button, again).is_none());
}

#[test]
fn buttons_for_the_library_say_why_they_wait() {
    let (client, mut harness) = start();
    let place =
        |path: &str| json!({"path": path, "exists": true, "items": 1, "size": 3, "free": 9, "problem": ""});
    answer(&client, "library show", json!({"songs": place("/music"), "playlists": place("/lists")}));
    super::suggestions::hold(&client);
    super::changed_meanwhile::run(&mut harness, |model, ui| {
        model.shared.run(ui, "Work", crate::args!["sync"])
    });
    harness.app.page = Page::Settings;
    harness.frame();
    draw_until(&mut harness, "the groups", |harness| harness.find(Role::Link, "Library settings").is_some());
    harness.click(Role::Link, "Library settings");
    until(&mut harness, "Wait until that is done, or cancel it in Activity.");
}

#[test]
fn large_numbers_are_written_alike() {
    assert_eq!(crate::text::count_tracks(2168), "2,168 songs");
    assert_eq!(crate::text::count_plays(1), "1 play");
}
