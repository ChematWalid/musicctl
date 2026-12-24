//! Keys and passwords of services. The GUI learns only whether there is one: a value is here while it is typed and
//! sent, and nowhere else.

use std::fmt;

use cpui::Ui;
use serde::Deserialize;
use serde_json::Value;

use super::message::message;
use super::shared::Shared;

/// The dialog that takes one.
pub const SECRET: &str = "secret";

/// A key or password that musicctl can use, without its value.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Secret {
    pub key: String,
    pub label: String,
    pub help: String,
    /// Where to get it; may be empty.
    pub page: String,
    /// Whether there is one; `None` when nobody knows, as the saved ones cannot be read. `note` says why.
    pub set: Option<bool>,
    pub origin: Origin,
    /// There is a saved one, which can be removed.
    pub in_file: bool,
    /// The variable of the environment that counts before the saved one.
    pub variable: String,
    /// What to know when the saved one is not the one that counts.
    pub note: String,
}

/// Where the one that counts comes from.
#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Origin {
    Environment,
    File,
    Config,
    /// There is none.
    #[default]
    #[serde(other)]
    Nowhere,
}

/// What is typed: no output shows it, and its memory is overwritten in the end.
#[derive(Default)]
pub struct Typed(pub String);

impl fmt::Debug for Typed {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("Typed(hidden)")
    }
}

impl Drop for Typed {
    fn drop(&mut self) {
        let mut bytes = std::mem::take(&mut self.0).into_bytes();
        bytes.fill(0);
        std::hint::black_box(&bytes);
    }
}

/// The dialog, while it is open.
#[derive(Debug)]
pub struct Asked {
    pub secret: Secret,
    pub value: Typed,
    /// Another one each time: the undo history of a field is of its name, and would know the last value.
    pub number: u64,
}

impl Shared {
    pub fn ask_secret(&mut self, ui: &mut Ui<'_>, secret: Secret) {
        self.questions.secrets_asked += 1;
        let number = self.questions.secrets_asked;
        self.questions.secret = Some(Asked { secret, value: Typed::default(), number });
        ui.open_dialog(SECRET);
    }

    /// Sends what was typed, once.
    pub fn save_secret(&mut self, ui: &Ui<'_>, Asked { secret, value, .. }: Asked) {
        self.change_secret(ui, secret, Some(value), "Saved");
    }

    pub fn remove_secret(&mut self, ui: &mut Ui<'_>, secret: Secret) {
        let title = format!("Remove {}?", secret.label);
        let text = "The saved one is deleted on this computer. It cannot be brought back.";
        self.ask(ui, title, text, "Remove", |model, ui| {
            model.shared.change_secret(ui, secret, None, "Removed");
        });
    }

    fn change_secret(&mut self, ui: &Ui<'_>, secret: Secret, value: Option<Typed>, done: &'static str) {
        self.call(
            ui,
            move |client| client.secret(&secret.key, value.as_ref().map(|typed| typed.0.as_str())),
            move |model, ui, result: Result<Value, String>| {
                model.shared.options.reload();
                model.settings.accounts.status.reload();
                match result.map(|row| serde_json::from_value::<Secret>(row).unwrap_or_default()) {
                    Ok(now) => {
                        let toast = message(ui, format!("{done}: {}", now.label)).success();
                        if !now.note.is_empty() {
                            toast.description(now.note).persistent();
                        }
                    }
                    Err(error) => model.shared.error = Some(error.into()),
                }
            },
        );
    }
}
