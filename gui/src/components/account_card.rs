//! An online service: whether its login works, and the steps to log in or out.

use cpui::{IconName, Ui};

use super::loaded::loaded;
use super::problem::explained;
use super::remedy::helps;
use crate::nav::Command;
use crate::state::accounts::{Account, Connection, Login};
use crate::state::dismiss::Dismissible;
use crate::state::remedy::{HasRemedy, remedy};
use crate::theme::{grown, size, space};

pub struct AccountCard<'a> {
    pub name: &'a str,
    /// What the login is for.
    pub about: &'a str,
    /// The page to log in at, when Tarab does not name one; may be empty.
    pub page: &'a str,
    /// What to do after the login has started, in this order.
    pub steps: &'a [&'a str],
    /// Whether the user must copy something to finish the login.
    pub needs_code: bool,
    /// Whether playlists can be synced from there.
    pub has_playlists: bool,
}

pub enum AccountEvent {
    LogIn,
    LogOut,
    /// Ask the service whether it accepts the login.
    Check,
    /// Go where its playlists are synced.
    Sync,
    OpenPage(String),
    /// With what the user typed or pasted.
    Finish(String),
    /// Forget the login that has started.
    Cancel,
}

impl AccountCard<'_> {
    /// `account` is there once its state is known, `login` when one has started. While `busy`,
    /// something is being changed; while `checking`, the services are asked.
    pub fn show(
        &self,
        ui: &mut Ui<'_>,
        account: Option<&Account>,
        login: Option<&mut Login>,
        busy: bool,
        checking: bool,
    ) -> Option<AccountEvent> {
        let mut event = None;
        let mut asking = ui.local("asking", || false);
        ui.column().w_fill().pb(space::PAGE).gap(space::MEDIUM).children(|ui| {
            ui.row().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
                ui.column().w_fill().gap(space::TIGHT).children(|ui| {
                    self.heading(ui, account, checking);
                });
                if let Some(account) = account {
                    let buttons = ui.flow().gap(space::MEDIUM).justify_end();
                    event =
                        buttons.children(|ui| self.buttons(ui, account, login.is_some(), busy, &mut asking));
                }
            });
            if let Some(account) = account {
                detail(ui, account);
                event = event.take().or(self.next(ui, account, checking));
            }
            if asking {
                event = self.log_out(ui, busy, &mut asking).or(event.take());
            }
            if let Some(login) = login {
                event = self.login(ui, login, busy).or(event.take());
            }
        });
        ui.local_mut("asking", || false, |kept| *kept = asking);
        event
    }

    /// Its name, whether it works, and what it is for.
    fn heading(&self, ui: &mut Ui<'_>, account: Option<&Account>, checking: bool) {
        ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
            ui.heading(self.name);
            if let Some(account) = account {
                state(ui, account, checking);
            }
        });
        ui.text(self.about).muted().w_fill();
    }

    /// To log in and out. `asking` is whether the question about that is open.
    fn buttons(
        &self,
        ui: &mut Ui<'_>,
        account: &Account,
        logging_in: bool,
        busy: bool,
        asking: &mut bool,
    ) -> Option<AccountEvent> {
        let mut event = None;
        let (text, main) = match account.state {
            Connection::Connected => ("Log in again", false),
            Connection::Unconfigured => return None,
            Connection::Expired => ("Log in again", true),
            Connection::Disconnected => ("Log in", true),
        };
        let button = ui.button(text).icon(IconName::LogIn).disabled(busy);
        let button = if main && !logging_in { button.primary() } else { button.outline() };
        if button.aria_label(format_args!("{text} to {}", self.name)).clicked() {
            event = Some(AccountEvent::LogIn);
        }
        if account.is_saved() {
            let button = ui.button("Log out").icon(IconName::LogOut).ghost().disabled(busy);
            if button.aria_label(format_args!("Log out of {}", self.name)).clicked() {
                asking.activate(ui);
            }
        }
        event
    }

    /// On to the playlists, or to ask the service again when it has not confirmed the login.
    fn next(&self, ui: &mut Ui<'_>, account: &Account, checking: bool) -> Option<AccountEvent> {
        if account.state != Connection::Connected {
            return None;
        }
        if account.confirmed {
            let button = self.has_playlists.then(|| ui.button("Sync your playlists").icon(IconName::Sync))?;
            let button = button.outline().small();
            let button = button.aria_label(format_args!("Sync your playlists from {}", self.name));
            return button.clicked().then_some(AccountEvent::Sync);
        }
        if checking {
            return None;
        }
        let button = ui.button("Check again").icon(IconName::Refresh).outline().small();
        let button = button.aria_label(format_args!("Check the login to {} again", self.name));
        button.clicked().then_some(AccountEvent::Check)
    }

    /// Asks whether to log out; `asking` ends with an answer.
    fn log_out(&self, ui: &mut Ui<'_>, busy: bool, asking: &mut bool) -> Option<AccountEvent> {
        let mut event = None;
        ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
            ui.text(format_args!("Log out of {}? The saved login is deleted here.", self.name)).w_fill();
            let stay = ui.button("Stay logged in").outline().small().clicked();
            if ui.button("Log out now").danger().small().disabled(busy).clicked() {
                event = Some(AccountEvent::LogOut);
            }
            *asking = !stay && event.is_none();
        });
        event
    }

    /// What to do now, with a button for the page `url` (may be empty).
    fn steps(&self, ui: &mut Ui<'_>, url: &str) -> Option<AccountEvent> {
        for (number, step) in (1..).zip(self.steps) {
            ui.text(format_args!("{number}. {step}")).w_fill().selectable();
        }
        if url.is_empty() {
            return None;
        }
        ui.text(url).muted().text_sm().w_fill().selectable();
        let open = ui.button("Open in the browser").icon(IconName::ExternalLink).primary().clicked();
        open.then(|| AccountEvent::OpenPage(url.to_owned()))
    }

    fn login(&self, ui: &mut Ui<'_>, login: &mut Login, busy: bool) -> Option<AccountEvent> {
        let mut event = None;
        loaded(ui, &login.started, |_, _| {});
        if let Some(started) = &login.started.value {
            event = self.steps(ui, started["url"].as_str().unwrap_or(self.page));
        }
        if let Some(error) = &login.error {
            ui.column().w_fill().gap(space::TIGHT).children(|ui| {
                explained(ui, error);
                helps_elsewhere(ui, error);
            });
        }
        ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
            if login.started.value.is_some() {
                if self.needs_code {
                    let width = grown(&ui.theme(), size::INPUT_CODE);
                    let input = ui.text_input(&mut login.code).password().w(width);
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
                    event = Some(AccountEvent::Finish(login.code.clone()));
                }
            }
            if ui.button("Cancel").ghost().aria_label("Cancel the login").disabled(busy).clicked() {
                event = Some(AccountEvent::Cancel);
            }
        });
        event
    }
}

/// Why it does not work, or what could not be checked.
fn detail(ui: &mut Ui<'_>, account: &Account) {
    let Some(detail) = &account.detail else { return };
    match account.state {
        Connection::Expired => drop(ui.alert(detail).warning().title("Log in again")),
        Connection::Unconfigured => drop(ui.alert(detail).title("Set this up first")),
        _ => drop(ui.text(detail).muted().w_fill().selectable()),
    }
    helps_elsewhere(ui, account);
}

/// The button for what helps, unless it would lead to this page.
fn helps_elsewhere(ui: &mut Ui<'_>, about: &impl HasRemedy) {
    if remedy(about.problem().action).is_none_or(|(_, command)| command != Command::Accounts) {
        helps(ui, about);
    }
}

fn state(ui: &mut Ui<'_>, account: &Account, checking: bool) {
    match account.state {
        Connection::Connected if !account.confirmed && checking => drop(ui.badge("Checking…")),
        Connection::Connected if !account.confirmed => {
            ui.badge("Saved, not confirmed").warning().icon(IconName::Warning);
        }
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
