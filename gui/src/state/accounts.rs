//! Logins: whether they work, their start, the page to allow access on, and their end.

use std::collections::HashMap;

use cpui::Ui;
use serde::Deserialize;
use serde_json::Value;

use super::envelope::Envelope;
use super::loaded::{Answer, Loaded, answer};
use super::message::message;
use super::problem::{Action, Problem};
use super::remedy::HasRemedy;
use super::shared::Shared;
use super::waiting::Came;
use crate::args;
use crate::platform::browser;

/// The login of one service, as `tarab auth status` tells it.
#[derive(Clone, Debug, Deserialize)]
pub struct Account {
    pub service: String,
    pub state: Connection,
    /// The user's name there, when known.
    #[serde(default)]
    pub account: Option<String>,
    /// Why it does not work, or what could not be checked.
    #[serde(default)]
    pub detail: Option<String>,
    /// What helps.
    #[serde(default)]
    pub action: Action,
    /// Whether the service has just said that it accepts the login; else it is only saved here.
    #[serde(default)]
    pub confirmed: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Connection {
    Connected,
    /// The service no longer accepts the saved login.
    Expired,
    Disconnected,
    /// Something is missing before a login is possible.
    Unconfigured,
}

impl HasRemedy for Account {
    fn problem(&self) -> Problem {
        Problem { action: self.action, ..Problem::default() }
    }
}

impl Account {
    /// Whether there is a saved login, good or not.
    pub fn is_saved(&self) -> bool {
        matches!(self.state, Connection::Connected | Connection::Expired)
    }
}

/// A login that has started.
#[derive(Default)]
pub struct Login {
    /// Has the page to open as `url`.
    pub started: Loaded<Value>,
    /// What the user pasted. Secret.
    pub code: String,
    /// Why it could not be finished.
    pub error: Option<Problem>,
}

#[derive(Default)]
pub struct Accounts {
    pub status: Loaded<Vec<Account>>,
    /// The logins that have started, by service.
    pub logins: HashMap<&'static str, Login>,
}

impl Accounts {
    /// Someone logged in or out. What was known about those services no longer holds, and if it is
    /// `done`, neither does a login that was started here.
    pub fn changed(&mut self, concerned: impl Fn(&str) -> bool, done: bool) {
        if done {
            self.logins.retain(|service, _| !concerned(service));
        }
        if let Some(known) = &mut self.status.value {
            known.retain(|account| !concerned(&account.service));
        }
        self.status.reload();
    }
}

impl Shared {
    /// Reads the saved logins, then asks the services whether they still accept them.
    ///
    /// The file of a login does not tell whose it is or whether it was refused; the last answer of the
    /// service does, until the next one comes. Without an answer, what is saved stays shown.
    pub fn read_accounts(&self, ui: &Ui<'_>, slot: &mut Loaded<Vec<Account>>) {
        let request = slot.begin();
        let ask = |check: bool| {
            let mut args = args!["auth", "status"];
            args.extend(check.then(|| "--check".into()));
            move |client: &dyn super::client::Client| answer::<Vec<Account>>(client.command(&args))
        };
        self.call(ui, ask(false), move |model, ui, mut saved| {
            let slot = &mut model.settings.accounts.status;
            let Some(accounts) = &mut saved.value else {
                slot.finish(request, saved);
                return;
            };
            for account in accounts.iter_mut().filter(|it| it.state == Connection::Connected) {
                let mut known = slot.value.iter().flatten();
                let same = |old: &&Account| old.service == account.service;
                if let Some(old) = known.find(same).filter(|old| old.is_saved()) {
                    account.clone_from(old);
                }
            }
            if !slot.is_latest(request) {
                return;
            }
            slot.finish(request, saved);
            let request = slot.begin();
            model.shared.call(ui, ask(true), move |model, _, checked| {
                let slot = &mut model.settings.accounts.status;
                let value = checked.value.or_else(|| slot.value.clone());
                slot.finish(request, Answer { value, ..checked });
            });
        });
    }

    /// Starts a login; its page to open goes to its slot.
    pub fn start_login(&self, ui: &Ui<'_>, service: &'static str, name: &str, slot: &mut Loaded<Value>) {
        let request = slot.begin();
        let title = format!("Log in to {name}");
        self.ask_tarab(ui, title, args!["auth", service, "--start"], move |model, _, started, came| {
            let logins = &mut model.settings.accounts.logins;
            if came == Came::NotNow {
                logins.remove(service);
            } else if let Some(login) = logins.get_mut(service) {
                login.started.finish(request, answer(started));
            }
        });
    }

    /// Ends the login to `service`, called `name`, with what the user copied; may be empty.
    pub fn finish_login(&mut self, ui: &Ui<'_>, service: &'static str, name: &str, code: &str) {
        let code = code.trim();
        let last = if code.is_empty() { "--finish".into() } else { format!("--finish={code}") };
        self.change_login(
            ui,
            service,
            args!["auth", service, last],
            format!("Your login to {name} is saved"),
        );
    }

    pub fn log_out(&mut self, ui: &Ui<'_>, service: &'static str, name: &str) {
        self.change_login(ui, service, args!["auth", service, "--logout"], format!("Logged out of {name}"));
    }

    /// Runs `args`; what goes wrong is shown at the service's card.
    fn change_login(&mut self, ui: &Ui<'_>, service: &'static str, args: Vec<String>, done: String) {
        self.change(ui, args, move |model, ui, result| {
            let result = result.map_err(Problem::from).and_then(Envelope::worked);
            let accounts = &mut model.settings.accounts;
            accounts.changed(|it| it == service, result.is_ok());
            match result {
                Ok(_) => {
                    message(ui, done).success();
                }
                Err(error) => accounts.logins.entry(service).or_default().error = Some(error),
            }
        });
    }

    /// Opens a web page in the browser.
    pub fn open_url(&self, ui: &Ui<'_>, url: String) {
        if !url.starts_with("https://") && !url.starts_with("http://") {
            return;
        }
        self.call(
            ui,
            move |_| browser::open(&url),
            |model, _, opened| {
                if !opened.unwrap_or(false) {
                    model.shared.error = Some("Cannot open the browser: copy the address instead.".into());
                }
            },
        );
    }
}
