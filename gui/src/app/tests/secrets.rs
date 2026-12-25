//! Keys and passwords: a value goes to musicctl once, and is nowhere else.

use cpui::{Key, Shortcut};

use super::features::{answer, until};
use super::settings::{open_group, options};
use super::*;

const VALUE: &str = "made-up-value-4711";
const LABEL: &str = "Last.fm API key";

/// The page Accounts, where the first key of Last.fm is like this.
fn accounts(changes: Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, "auth status", json!([]));
    tell(&client, &changes);
    harness.app.shared.options.reload();
    harness.resize(1200, 2400);
    harness.click(Role::Link, "Settings");
    open_group(&mut harness, "Accounts");
    until(&mut harness, "Keys and passwords");
    harness.settle();
    calls(&client);
    (client, harness)
}

fn tell(client: &Fake, changes: &Value) {
    let mut all = options(&[]);
    let rows = all["secrets"].as_array_mut().unwrap();
    let row = rows.iter_mut().find(|row| row["key"] == "lastfm.api_key").unwrap();
    for (name, value) in changes.as_object().unwrap() {
        row[name] = value.clone();
    }
    *client.kept.lock().unwrap() = row.clone();
    answer(client, "config options", all);
}

fn type_value(harness: &mut Harness<Gui>) {
    harness.click(Role::Button, &format!("Set… {LABEL}"));
    harness.settle();
    harness.type_text(VALUE);
    harness.settle();
    assert_eq!(typed(harness), VALUE);
}

fn typed(harness: &Harness<Gui>) -> &str {
    &harness.app.shared.questions.secret.as_ref().unwrap().value.0
}

/// Whether any text of the accessibility tree has the value.
fn is_shown(harness: &Harness<Gui>) -> bool {
    let roles = [
        Role::PasswordInput,
        Role::TextInput,
        Role::Label,
        Role::Button,
        Role::Status,
        Role::Alert,
        Role::Heading,
    ];
    roles.into_iter().flat_map(|role| harness.all(role)).any(|it| {
        let texts = [it.node.label(), it.node.value(), it.node.description(), it.node.placeholder()];
        texts.into_iter().flatten().any(|text| text.contains(VALUE))
    })
}

#[test]
fn a_value_is_sent_once_and_is_nowhere_else() {
    let (client, mut harness) = accounts(json!({}));
    type_value(&mut harness);
    picture(&harness, "secret-dialog");
    assert!(!is_shown(&harness), "it is masked for a screen reader too");
    assert!(!format!("{:?}", harness.app.shared.questions.secret).contains(VALUE));
    tell(&client, &json!({"set": true, "origin": "file", "in_file": true}));
    harness.click(Role::Button, "Save");
    until(&mut harness, "Saved: Last.fm API key");
    until(&mut harness, "Set");
    harness.settle();
    let sent = client.secrets.lock().unwrap().clone();
    assert_eq!(sent, [("lastfm.api_key".to_owned(), Some(VALUE.to_owned()))]);
    assert!(harness.app.shared.questions.secret.is_none() && !is_shown(&harness));
    assert!(calls(&client).iter().all(|line| !line.contains(VALUE)));
    assert!(harness.app.shared.jobs.all().is_empty(), "no job");
    assert!(harness.app.model.settings.drafts.texts.is_empty());
    assert!(!serde_json::to_string(&harness.app.window.state).unwrap().contains(VALUE));
    picture(&harness, "secrets");
}

#[test]
fn a_value_that_was_not_saved_is_gone() {
    let (client, mut harness) = accounts(json!({}));
    type_value(&mut harness);
    harness.shortcut(Shortcut::command('z'));
    assert_ne!(typed(&harness), VALUE, "Undo works while it is typed");
    harness.shortcut(Shortcut::command('z').shift());
    assert_eq!(typed(&harness), VALUE);
    harness.click(Role::Button, "Cancel");
    harness.settle();
    assert!(harness.app.shared.questions.secret.is_none());
    harness.click(Role::Button, &format!("Set… {LABEL}"));
    harness.settle();
    harness.shortcut(Shortcut::command('z'));
    harness.settle();
    assert_eq!(typed(&harness), "", "Undo does not know it");
    assert!(client.secrets.lock().unwrap().is_empty());
}

#[test]
fn what_musicctl_refuses_is_said_without_the_value() {
    let (client, mut harness) = accounts(json!({}));
    *client.refuses.lock().unwrap() = Some("The file cannot be written.".into());
    type_value(&mut harness);
    harness.key(Key::Enter);
    until(&mut harness, "The file cannot be written.");
    harness.settle();
    assert_eq!(client.secrets.lock().unwrap().len(), 1, "it is not sent again");
    assert!(harness.app.shared.questions.secret.is_none() && !is_shown(&harness));
}

#[test]
fn one_from_the_environment_is_changed_there() {
    let note = "MUSICCTL_LASTFM_API_KEY counts before the one that is saved here.";
    let (client, mut harness) =
        accounts(json!({"set": true, "origin": "environment", "in_file": true, "note": note}));
    assert!(shows(&harness, "Set by MUSICCTL_LASTFM_API_KEY in the environment") && shows(&harness, note));
    for name in ["Set…", "Change…"] {
        assert!(harness.find(Role::Button, &format!("{name} {LABEL}")).is_none());
    }
    harness.click(Role::Button, &format!("Remove… {LABEL}"));
    harness.settle();
    assert!(client.secrets.lock().unwrap().is_empty(), "it asks first");
    harness.click(Role::Button, "Remove");
    until(&mut harness, "Removed: Last.fm API key");
    assert_eq!(client.secrets.lock().unwrap().clone(), [("lastfm.api_key".to_owned(), None)]);
}

#[test]
fn nobody_knows_what_a_damaged_file_has() {
    let note = "secrets.toml is damaged.";
    let (_, harness) = accounts(json!({"set": null, "origin": "", "in_file": true, "note": note}));
    assert!(shows(&harness, "Unknown") && shows(&harness, note));
    for name in ["Set…", "Change…", "Remove…"] {
        assert!(harness.find(Role::Button, &format!("{name} {LABEL}")).is_none(), "{name}");
    }
    assert!(harness.find(Role::Button, &format!("Where to get it: {LABEL}")).is_some());
}
