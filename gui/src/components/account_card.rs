//! An online service: whether its login works, and the steps to log in or out.

use cpui::{IconName, Ui};
use serde_json::Value;

use super::loaded::loaded;
use super::problem::problem;
use crate::state::accounts::{Account, Connection};
use crate::state::loaded::Loaded;
use crate::theme::{size, space};

pub struct AccountCard<'a> {
    pub name: &'a str,
    /// What the login is for.
    pub about: &'a str,
    /// What to do after the login has started.
    pub steps: &'a str,
    /// Whether the user must copy something to finish the login.
    pub needs_code: bool,
}

/// A login that has started.
#[derive(Default)]
pub struct Login {
    /// Has the page to open as `url`.
    pub started: Loaded<Value>,
    /// What the user pasted. Secret.
    pub code: String,
    /// Why it could not be finished.
    pub error: Option<String>,
}

pub enum AccountEvent {
    LogIn,
    LogOut,
    OpenPage(String),
    /// With what the user typed or pasted.
    Finish(String),
    /// Forget the login that has started.
    Cancel,
}

impl AccountCard<'_> {
    /// `account` is there once its state is known, `login` when one has started. While `busy`,
    /// something is being changed.
    pub fn show(
        &self,
        ui: &mut Ui<'_>,
        account: Option<&Account>,
        login: Option<&mut Login>,
        busy: bool,
    ) -> Option<AccountEvent> {
        let mut event = None;
        let mut asking = ui.local("asking", || false);
        ui.column().w_fill().pb(space::PAGE).gap(space::MEDIUM).children(|ui| {
            ui.row().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
                ui.column().w_fill().gap(space::TIGHT).children(|ui| {
                    ui.row().gap(space::SMALL).items_center().children(|ui| {
                        ui.heading(self.name);
                        if let Some(account) = account {
                            state(ui, account);
                        }
                    });
                    ui.text(self.about).muted().w_fill();
                });
                let Some(account) = account else { return };
                let (text, main) = match account.state {
                    Connection::Connected => ("Log in again", false),
                    Connection::Unconfigured => return,
                    Connection::Expired => ("Log in again", true),
                    Connection::Disconnected => ("Log in", true),
                };
                let button = ui.button(text).icon(IconName::LogIn).disabled(busy);
                let button = if main && login.is_none() { button.primary() } else { button.outline() };
                if button.aria_label(format_args!("{text} to {}", self.name)).clicked() {
                    event = Some(AccountEvent::LogIn);
                }
                if account.is_saved() {
                    let button = ui.button("Log out").icon(IconName::LogOut).ghost().disabled(busy || asking);
                    asking |= button.aria_label(format_args!("Log out of {}", self.name)).clicked();
                }
            });
            if let Some(Account { detail: Some(detail), state, .. }) = account {
                match state {
                    Connection::Expired => drop(ui.alert(detail).warning().title("Log in again")),
                    Connection::Unconfigured => drop(ui.alert(detail).title("Set this up first")),
                    _ => drop(ui.text(detail).muted().w_fill().selectable()),
                }
            }
            if asking {
                ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
                    ui.text(format_args!("Log out of {}? The saved login is deleted here.", self.name))
                        .w_fill();
                    let stay = ui.button("Stay logged in").outline().small().clicked();
                    if ui.button("Log out now").danger().small().disabled(busy).clicked() {
                        event = Some(AccountEvent::LogOut);
                    }
                    asking = !stay && event.is_none();
                });
            }
            if let Some(login) = login {
                event = self.login(ui, login, busy).or(event.take());
            }
        });
        ui.local_mut("asking", || false, |kept| *kept = asking);
        event
    }

    fn login(&self, ui: &mut Ui<'_>, login: &mut Login, busy: bool) -> Option<AccountEvent> {
        let mut event = None;
        loaded(ui, &login.started, |_, _| {});
        if let Some(started) = &login.started.value {
            ui.text(self.steps).w_fill().selectable();
            if let Some(url) = started["url"].as_str() {
                ui.text(url).muted().text_sm().w_fill().selectable();
                if ui.button("Open in the browser").icon(IconName::ExternalLink).primary().clicked() {
                    event = Some(AccountEvent::OpenPage(url.to_owned()));
                }
            }
        }
        if let Some(error) = &login.error {
            problem(ui, error);
        }
        ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
            if login.started.value.is_some() {
                if self.needs_code {
                    let input = ui.text_input(&mut login.code).password().w(size::INPUT_CODE);
                    input.placeholder("Paste what you copied").aria_label("What you copied");
                    if ui.button("Use the clipboard").outline().disabled(busy).clicked() {
                        match ui.clipboard_text().filter(|text| !text.trim().is_empty()) {
                            Some(copied) => event = Some(AccountEvent::Finish(copied)),
                            None => login.error = Some("The clipboard is empty.".into()),
                        }
                    }
                }
                let ready = !self.needs_code || !login.code.trim().is_empty();
                if ui.button("Finish").primary().disabled(!ready || busy).clicked() {
                    event = Some(AccountEvent::Finish(std::mem::take(&mut login.code)));
                }
            }
            if ui.button("Cancel").ghost().aria_label("Cancel the login").disabled(busy).clicked() {
                event = Some(AccountEvent::Cancel);
            }
        });
        event
    }
}

fn state(ui: &mut Ui<'_>, account: &Account) {
    match account.state {
        Connection::Connected => {
            let text = match &account.account {
                Some(name) => format!("Connected as {name}"),
                None => "Connected".into(),
            };
            ui.badge(text).success().icon(IconName::Success);
        }
        Connection::Expired => drop(ui.badge("Login expired").warning().icon(IconName::Warning)),
        Connection::Disconnected => drop(ui.badge("Not connected")),
        Connection::Unconfigured => drop(ui.badge("Not set up").icon(IconName::Info)),
    }
}
