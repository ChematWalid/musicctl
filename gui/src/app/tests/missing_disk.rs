//! The disk of the library is not there when the window opens.

use super::features::{until, until_called};
use super::*;

const EMPTY: &str = "The folder of the songs is empty, and not the one that had songs before: /mnt/music. \
    Connect its disk first. Only to begin anew, use the empty folder.";
const GONE: &str = "The folder of the songs is not there: /mnt/disk/Tracks. Connect its disk first. \
    If it is to be a new folder, make it.";

fn without_disk(message: &str, action: &str) -> (Arc<Fake>, Harness<Gui>) {
    let client = Arc::new(Fake::default());
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "MusicctlError", "message": message, "exit_code": 1, "action": action}});
    client.answers.lock().unwrap().push((String::new(), refused));
    let mut harness = Harness::with(Setup::new(), Gui::new(client.clone(), Window::default()));
    harness.resize(1200, 760);
    until(&mut harness, "Look again");
    harness.settle();
    (client, harness)
}

#[test]
fn looking_again_comes_before_the_other_way() {
    for (name, message, action, other) in [
        ("empty", EMPTY, "keep_library", "Use the empty folder…"),
        ("gone", GONE, "connect_disk", "Show the folders"),
    ] {
        for (size, text) in [("normal", 1.0), ("large-text", 1.5)] {
            let (_, mut harness) = without_disk(message, action);
            harness.ctx.set_theme(crate::theme::light(Default::default()));
            harness.ctx.set_system_text_scale(text);
            harness.settle();
            picture(&harness, &format!("disk-{name}-{size}"));
            let (first, second) =
                (harness.get(Role::Button, "Look again").rect(), harness.get(Role::Button, other).rect());
            assert!(first.x + first.w <= second.x, "{name} {size}: {first:?} {second:?}");
        }
    }
}

#[test]
fn an_empty_folder_is_only_used_after_a_question() {
    let (client, mut harness) = without_disk(EMPTY, "keep_library");
    calls(&client);
    harness.click(Role::Button, "Use the empty folder…");
    harness.settle();
    assert!(shows(&harness, "downloads the songs again"));
    picture(&harness, "disk-question");
    harness.click(Role::Button, "Cancel");
    harness.settle();
    assert!(calls(&client).is_empty());
    harness.click(Role::Button, "Use the empty folder…");
    harness.settle();
    harness.click(Role::Button, "Use the empty folder");
    until_called(&client, &mut harness, "library keep");
}

#[test]
fn a_disk_that_is_back_is_found_by_the_button_and_without_it() {
    for by_button in [true, false] {
        let (client, mut harness) = without_disk(GONE, "connect_disk");
        client.answers.lock().unwrap().clear();
        if by_button {
            harness.click(Role::Button, "Look again");
        } else {
            draw_until(&mut harness, "it looks for the disk", |it| it.app.model.missing_disk.is_some());
            let began = harness.app.model.missing_disk.unwrap();
            harness.app.model.missing_disk = began.checked_sub(Duration::from_secs(6));
        }
        until(&mut harness, "Good evening");
        wait(&mut harness, idle);
        let model = &harness.app.model;
        assert!(model.shared.playlists.error.is_none() && model.browse.tracks.error.is_none());
        assert!(model.missing_disk.is_none());
    }
}
