//! The config file and the logins. One module per tab.

mod accounts;
mod options;

use cpui::{IconName, Ui};
use serde_json::Value;

use self::accounts::Accounts;
use self::options::{Options, window_options};
use crate::args;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::state::activity::{Entry, RunState};
use crate::state::config::flatten;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::state::window::WhenClosed;
use crate::theme::space;

#[derive(Default)]
pub struct Settings {
    tab: Tab,
    config: Loaded<Value>,
    options: Options,
    pub accounts: Accounts,
}

#[derive(Clone, Copy, Default, PartialEq)]
enum Tab {
    #[default]
    Options,
    Accounts,
    Other,
}

impl Settings {
    /// `when_closed` is kept by the window, not by musicctl.
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, when_closed: &mut Option<WhenClosed>) {
        header(ui, "Settings", "Changes are saved in musicctl's config file at once.");
        let tabs =
            [(Tab::Options, "Options"), (Tab::Accounts, "Accounts"), (Tab::Other, "Whole config file")];
        ui.tabs(&mut self.tab, &tabs).line();
        if self.config.is_new() {
            shared.read(ui, &mut self.config, |g| &mut g.settings.config, args!["config", "show"]);
        }
        ui.key(self.tab as u8, |ui| {
            ui.scroll().fill().gap(space::LARGE).children(|ui| match self.tab {
                Tab::Options => {
                    window_options(ui, when_closed);
                    self.options.show(ui, shared, &self.config);
                }
                Tab::Accounts => self.accounts.show(ui, shared),
                Tab::Other => self.other(ui, shared),
            });
        });
    }

    /// Every key of the config file.
    fn other(&self, ui: &mut Ui<'_>, shared: &mut Shared) {
        ui.text("Everything that can be set, also what is rarely needed. Change it here by its name, or in the file itself.").muted().w_fill();
        if ui.button("Set a key…").icon(IconName::Edit).outline().clicked() {
            shared.set_typed_key(ui);
        }
        loaded(ui, &self.config, |ui, config| {
            ui.description_list().children(|list| {
                for (key, value) in flatten("", config) {
                    list.key(&key, |list| list.item(&key).text(value));
                }
            });
        });
    }

    /// The config file was changed: shows it as it is now.
    pub fn saved(&mut self) {
        self.options.drafts.clear();
        self.config.reload();
    }

    pub fn show_accounts(&mut self) {
        self.tab = Tab::Accounts;
    }

    /// `entry` ran: it may have changed the config file, and the logins if it was about them.
    pub fn reload(&mut self, entry: &Entry) {
        self.config.reload();
        if entry.has("auth") && !entry.has("status") && !entry.has("--start") {
            self.accounts.changed(|service| entry.has(service), entry.state == RunState::Done);
        }
    }
}
