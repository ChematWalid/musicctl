//! A file of musicctl with choices of the user is damaged.

use super::features::{answer, until, until_called};
use super::*;

const MESSAGE: &str = "musicctl cannot read which songs you added to playlists yourself: \
    /home/mira/.local/state/musicctl/local_additions.json is damaged (Expecting value: line 1 column 1).";
const LOST: &str = "They are taken from the last snapshot of each playlist. A song that you added after that can go \
    from a synced playlist with the next sync; its file stays.";

fn with_damaged_file() -> (Arc<Fake>, Harness<Gui>) {
    let client = Arc::new(Fake::default());
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "DamagedFileError", "message": MESSAGE, "exit_code": 1, "action": "set_aside"}});
    client.answers.lock().unwrap().push((String::new(), refused));
    answer(
        &client,
        "--dry-run doctor --set-aside",
        json!({"damaged": [{"path": "local_additions.json",
        "holds": "which songs you added to playlists yourself", "lost": LOST}], "aside": []}),
    );
    let mut harness = Harness::with(Setup::new(), Gui::new(client.clone(), Window::default()));
    harness.resize(1200, 760);
    until(&mut harness, "Go on without it…");
    harness.settle();
    (client, harness)
}

#[test]
fn it_is_said_what_is_lost_before_it_is_set_aside() {
    for (size, text) in [("normal", 1.0), ("large-text", 1.5)] {
        let (client, mut harness) = with_damaged_file();
        harness.ctx.set_theme(crate::theme::light(Default::default()));
        harness.ctx.set_system_text_scale(text);
        harness.settle();
        picture(&harness, &format!("damaged-{size}"));
        harness.click(Role::Button, "Go on without it…");
        draw_until(&mut harness, "the question", |harness| harness.app.shared.questions.question.is_some());
        harness.settle();
        assert!(shows(&harness, LOST));
        picture(&harness, &format!("damaged-question-{size}"));
        assert!(!calls(&client).iter().any(|line| line == "doctor --set-aside"));
        harness.click(Role::Button, "Go on without it");
        until_called(&client, &mut harness, "doctor --set-aside");
    }
}

#[test]
fn nothing_is_asked_when_the_file_can_be_read_again() {
    let (client, mut harness) = with_damaged_file();
    client.answers.lock().unwrap().clear();
    answer(&client, "--dry-run doctor --set-aside", json!({"damaged": [], "aside": []}));
    harness.click(Role::Button, "Go on without it…");
    until(&mut harness, "Good evening");
}
