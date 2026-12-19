//! An online service, with the steps to log in to it.

use cpui::{IconName, Ui};
use serde_json::Value;

use super::loaded::loaded;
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
pub struct Login<'a> {
    /// Has the page to open as `url`.
    pub started: &'a Loaded<Value>,
    /// What the user pasted. Secret.
    pub code: &'a mut String,
    /// Something is being changed: it cannot be finished now.
    pub busy: bool,
}

pub enum AccountEvent {
    LogIn,
    OpenPage(String),
    /// With what the user typed or pasted.
    Finish(String),
    /// With what is in the clipboard, but that is empty.
    NothingCopied,
}

impl AccountCard<'_> {
    /// `login` is there when this account's login has started.
    pub fn show(&self, ui: &mut Ui<'_>, login: Option<Login<'_>>) -> Option<AccountEvent> {
        let mut event = None;
        ui.card().w_fill().children(|ui| {
            ui.row().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
                ui.column().w_fill().gap(space::HAIR).children(|ui| {
                    ui.heading(self.name);
                    ui.text(self.about).muted().w_fill();
                });
                let button = ui.button("Log in").icon(IconName::LogIn).outline();
                if button.aria_label(format_args!("Log in to {}", self.name)).clicked() {
                    event = Some(AccountEvent::LogIn);
                }
            });
            if let Some(login) = login {
                event = self.login(ui, login).or(event.take());
            }
        });
        event
    }

    fn login(&self, ui: &mut Ui<'_>, login: Login<'_>) -> Option<AccountEvent> {
        loaded(ui, login.started, |_, _| {});
        let started = login.started.value.as_ref()?;
        let mut event = None;
        ui.text(self.steps).w_fill().selectable();
        if let Some(url) = started["url"].as_str() {
            ui.text(url).muted().text_sm().w_fill().selectable();
            if ui.button("Open in the browser").icon(IconName::ExternalLink).primary().clicked() {
                event = Some(AccountEvent::OpenPage(url.to_owned()));
            }
        }
        ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
            if self.needs_code {
                let input = ui.text_input(login.code).password().w(size::INPUT_CODE);
                input.placeholder("Paste what you copied").aria_label("What you copied");
                if ui.button("Use the clipboard").outline().clicked() {
                    let copied = ui.clipboard_text().filter(|text| !text.trim().is_empty());
                    event = Some(copied.map_or(AccountEvent::NothingCopied, AccountEvent::Finish));
                }
            }
            let ready = !self.needs_code || !login.code.trim().is_empty();
            if ui.button("Finish").primary().disabled(!ready || login.busy).clicked() {
                event = Some(AccountEvent::Finish(std::mem::take(login.code)));
            }
        });
        event
    }
}
