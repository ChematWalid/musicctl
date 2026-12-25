//! What the page says with its buttons is not said again beside it.

use super::features::until;
use super::*;

const WHY: &str = "The folder of the songs is not there: /mnt/disk/Tracks.";
const OTHER: &str = "The song could not be added.";

fn refuse_all(client: &Fake) {
    let envelope = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "MusicctlError", "message": WHY, "exit_code": 1, "action": "show_library"}});
    client.answers.lock().unwrap().insert(0, (String::new(), envelope));
}

fn refused() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    refuse_all(&client);
    harness.app.page = Page::Playlists;
    harness.app.model.library_changed();
    until(&mut harness, WHY);
    until(&mut harness, "Read playlists again");
    harness.settle();
    (client, harness)
}

fn times(harness: &Harness<Gui>, text: &str) -> usize {
    [Role::Label, Role::Alert, Role::Status]
        .into_iter()
        .flat_map(|role| harness.all(role))
        .filter(|it| [it.name(), it.node.value()].into_iter().flatten().any(|words| words.contains(text)))
        .count()
}

#[test]
fn the_page_says_it_once_and_the_sidebar_only_that_there_is_nothing() {
    for (size, text) in [("normal", 1.0), ("large-text", 1.5)] {
        let (_, mut harness) = refused();
        harness.ctx.set_theme(crate::theme::light(Default::default()));
        harness.ctx.set_system_text_scale(text);
        harness.settle();
        let before = times(&harness, WHY);
        assert!(shows(&harness, "Show the folders"));
        picture(&harness, &format!("once-{size}"));
        harness.app.shared.error = Some(WHY.into());
        harness.settle();
        assert_eq!(times(&harness, WHY), before);
        assert!(!harness.app.error.is_shown() && !shows(&harness, "That did not work"));
    }
}

#[test]
fn a_message_goes_when_the_page_says_the_same_later() {
    let (client, mut harness) = start();
    harness.app.page = Page::Playlists;
    harness.app.shared.error = Some(WHY.into());
    harness.settle();
    assert!(harness.app.error.is_shown());
    refuse_all(&client);
    harness.app.model.library_changed();
    until(&mut harness, "Read playlists again");
    harness.settle();
    assert!(!harness.app.error.is_shown());
}

#[test]
fn another_message_is_still_shown() {
    let (_, mut harness) = refused();
    harness.app.shared.error = Some(OTHER.into());
    until(&mut harness, OTHER);
    assert!(harness.app.error.is_shown());
}

#[test]
fn the_player_does_not_say_it_too() {
    let client = Arc::new(Fake::default());
    refuse_all(&client);
    let mut window = Window::default();
    window.state.page = Page::Playlists;
    let mut harness = Harness::with(Setup::new(), Gui::new(client, window));
    harness.resize(1200, 760);
    until(&mut harness, "Read playlists again");
    wait(&mut harness, |gui| !gui.shared.controls.is_waiting());
    harness.settle();
    picture(&harness, "once-from-the-start");
    assert_eq!(times(&harness, WHY), times(&refused().1, WHY));
}
