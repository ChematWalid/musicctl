//! The config file and the logins. One module per tab.

mod accounts;
mod options;

use cpui::{IconName, Ui};
use serde_json::Value;

use self::accounts::Accounts;
use self::options::Options;
use crate::args;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::state::config::flatten;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::theme::space;

#[derive(Default)]
pub struct Settings {
    tab: Tab,
    config: Loaded<Value>,
    options: Options,
    accounts: Accounts,
}

#[derive(Clone, Copy, Default, PartialEq)]
enum Tab {
    #[default]
    Options,
    Accounts,
    Other,
}

impl Settings {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        header(ui, "Settings", "Changes are saved in musicctl's config file at once.");
        let tabs =
            [(Tab::Options, "Options"), (Tab::Accounts, "Accounts"), (Tab::Other, "Whole config file")];
        ui.tabs(&mut self.tab, &tabs).line();
        if self.config.is_new() {
            shared.read(ui, &mut self.config, |g| &mut g.settings.config, args!["config", "show"]);
        }
        ui.key(self.tab as u8, |ui| {
            ui.scroll().fill().gap(space::LARGE).children(|ui| match self.tab {
                Tab::Options => self.options.show(ui, shared, &self.config),
                Tab::Accounts => self.accounts.show(ui, shared),
                Tab::Other => self.other(ui, shared),
            });
        });
    }

    /// Every key of the config file.
    fn other(&self, ui: &mut Ui<'_>, shared: &mut Shared) {
        ui.text("Other keys can be changed in the file itself, or here by name.").muted().w_fill();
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

    /// The login that was started is done.
    pub fn logged_in(&mut self) {
        self.accounts.service = "";
    }
}
