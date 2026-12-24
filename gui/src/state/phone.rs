//! The songs of this computer in a music app on the phone: how it is with that, and turning it on and off.

use std::time::{Duration, Instant};

use cpui::Ui;
use serde::Deserialize;

use super::activity::Entry;
use super::loaded::Loaded;
use super::model::Model;
use super::secrets::Typed;
use super::shared::Shared;
use crate::args;
use crate::text::unix_time;

/// How often it is looked while it starts, and else, as a phone may have been here.
const WHILE_STARTING: Duration = Duration::from_secs(2);
const LOOK_AGAIN: Duration = Duration::from_secs(30);

/// Id of the dialog that shows a new password.
pub const PASSWORD: &str = "phone-password";

/// What `musicctl phone status` says.
#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct Status {
    /// The system runs it by itself.
    pub on: bool,
    /// It answers now, whoever started it.
    pub running: bool,
    /// Whether the system here can run it, else `why` not.
    pub possible: bool,
    pub why: String,
    /// Whether the system has it running; `None` while it is off.
    pub ok: Option<bool>,
    pub reach: Reach,
    /// Where it answers.
    pub addresses: Vec<String>,
    pub user: String,
    pub has_password: bool,
    /// The last login of an app.
    pub last_seen: Option<Seen>,
    pub apps: Vec<App>,
}

/// How the phone gets here.
#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Reach {
    Home,
    /// Something else takes it from this computer to the phone.
    #[default]
    #[serde(other)]
    Tailscale,
}

#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct Seen {
    at: String,
    pub app: String,
}

impl Seen {
    /// In seconds since 1970.
    pub fn time(&self) -> Option<f64> {
        unix_time(&self.at)
    }
}

/// An app that is known to work, for this `system` of a phone.
#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct App {
    pub name: String,
    pub system: String,
    pub page: String,
    /// What to set there; may be empty.
    pub hint: String,
    pub tried: Tried,
}

/// How far an app was tried with musicctl.
#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Tried {
    Phone,
    Emulator,
    /// Only what the app asks for.
    #[default]
    #[serde(other)]
    Requests,
}

impl Tried {
    pub fn words(self) -> &'static str {
        match self {
            Tried::Phone => "Tried on a real phone.",
            Tried::Emulator => "Tried in an Android emulator, not on a real phone yet.",
            Tried::Requests => "Not tried with the app itself yet.",
        }
    }
}

impl Status {
    /// It was turned on, and does not answer yet.
    pub fn is_starting(&self) -> bool {
        self.on && !self.running && self.ok == Some(true)
    }

    /// The part of the address that Tailscale has to know.
    pub fn port(&self) -> &str {
        self.addresses.first().and_then(|address| address.rsplit(':').next()).unwrap_or_default()
    }
}

/// What to type into the app. It is here only while the dialog shows it.
#[derive(Default)]
pub struct Login {
    pub user: String,
    pub password: Typed,
}

#[derive(Default)]
pub struct Phone {
    pub status: Loaded<Status>,
    looked: Option<Instant>,
    pub login: Option<Login>,
}

impl Phone {
    /// Reads how it is, for every frame that shows it.
    pub fn follow(&mut self, ui: &mut Ui<'_>, shared: &Shared) {
        if self.status.is_new() && !self.status.loading {
            self.looked = Some(Instant::now());
            shared.read(ui, &mut self.status, |model| &mut model.phone.status, args!["phone", "status"]);
        }
        let starting = self.status.value.as_ref().is_some_and(Status::is_starting);
        let wait = if starting { WHILE_STARTING } else { LOOK_AGAIN };
        if !self.status.loading && self.looked.is_some_and(|looked| looked.elapsed() >= wait) {
            self.status.reload();
        }
        ui.request_repaint_after(wait);
    }

    /// `entry` ended: it may have turned it on or off, or changed its settings.
    pub fn outdated(&mut self, entry: &Entry) {
        if entry.has("phone") || entry.has("config") {
            self.status.reload();
        }
    }

    /// The first time, it shows the password that was made.
    pub fn switch(&self, ui: &Ui<'_>, shared: &mut Shared, on: bool) {
        let first = on && self.status.value.as_ref().is_some_and(|status| !status.has_password);
        let (action, done) = if on {
            ("on", "The phone can play from here")
        } else {
            ("off", "The phone gets nothing from here now")
        };
        shared.act_then(ui, args!["phone", action], done, move |model, ui| {
            model.phone.status.reload();
            if first {
                model.shared.new_phone_password(ui);
            }
        });
    }

    /// Forgets the password when nobody looks at it any more.
    pub fn forget(&mut self, ui: &Ui<'_>) {
        if !ui.is_dialog_open(PASSWORD) {
            self.login = None;
        }
    }
}

impl Shared {
    /// Asks first if there is one, as the apps know that.
    pub fn ask_for_phone_password(&mut self, ui: &mut Ui<'_>, has_one: bool) {
        if !has_one {
            self.new_phone_password(ui);
            return;
        }
        let text = "The one that there is does not work any more then: every app has to get the new one.";
        self.ask(ui, "Make a new password?", text, "New password", |model, ui| {
            model.shared.new_phone_password(ui);
        });
    }

    fn new_phone_password(&self, ui: &Ui<'_>) {
        self.call(ui, |client| client.phone_password(), show_login);
    }
}

#[derive(Deserialize)]
struct Made {
    user: String,
    password: String,
}

fn show_login(model: &mut Model, ui: &mut Ui<'_>, made: Result<serde_json::Value, String>) {
    model.phone.status.reload();
    match made.and_then(|made| serde_json::from_value::<Made>(made).map_err(|error| error.to_string())) {
        Ok(Made { user, password }) => {
            model.phone.login = Some(Login { user, password: Typed(password) });
            ui.open_dialog(PASSWORD);
        }
        Err(error) => model.shared.error = Some(error.into()),
    }
}
