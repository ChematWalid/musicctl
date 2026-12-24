//! The file of the settings cannot be read when the window opens.

use super::features::{until, until_called};
use super::*;

const PLAIN: &str = "musicctl cannot read its settings: there is a mistake in line 5 of /home/mira/.config/musicctl/config.toml.";
const PARSER: &str = "Expected ']' at the end of a table declaration (at line 5, column 6)";
const KEPT: &str = "The file as it is now is kept beside it.";
const BACK: &str = "Use the last settings that worked";

fn with_broken_settings(action: &str) -> (Arc<Fake>, Harness<Gui>) {
    let client = Arc::new(Fake::default());
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "BrokenConfigError", "message": PLAIN, "detail": PARSER, "exit_code": 2,
                  "action": action}});
    client.answers.lock().unwrap().push((String::new(), refused));
    let mut harness = Harness::with(Setup::new(), Gui::new(client.clone(), Window::default()));
    harness.resize(1200, 760);
    until(&mut harness, PARSER);
    harness.settle();
    (client, harness)
}

#[test]
fn the_plain_words_come_first_and_the_file_is_said_to_stay() {
    for (size, text) in [("normal", 1.0), ("large-text", 1.5)] {
        let (client, mut harness) = with_broken_settings("restore_config");
        harness.ctx.set_theme(crate::theme::light(Default::default()));
        harness.ctx.set_system_text_scale(text);
        harness.settle();
        picture(&harness, &format!("settings-{size}"));
        assert!(shows(&harness, PLAIN));
        let y = |role, name| harness.get(role, name).rect().y;
        let (parser, button, kept) = (y(Role::Label, PARSER), y(Role::Button, BACK), y(Role::Label, KEPT));
        assert!(parser < button && button < kept, "{parser} {button} {kept}");
        harness.click(Role::Button, BACK);
        until_called(&client, &mut harness, "config restore");
    }
}

#[test]
fn nothing_is_offered_when_no_good_settings_are_known() {
    let (_, harness) = with_broken_settings("");
    assert!(shows(&harness, PLAIN) && !shows(&harness, KEPT) && !shows(&harness, BACK));
}
