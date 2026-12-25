//! The config file and the logins. One module per tab.

pub mod accounts;
pub mod library;
mod look;
mod options;
mod phone;

use cpui::{Time, Ui};
use serde_json::Value;

use self::options::window_options;
use crate::args;
use crate::components::header::header;
use crate::components::problem::problem;
use crate::components::section::section;
use crate::state::config::{self, flatten};
use crate::state::counting::Counting;
use crate::state::daily::Daily;
use crate::state::loaded::Loaded;
use crate::state::model::Model;
use crate::state::options::{LOOK, PHONE, Setting};
use crate::state::shared::Shared;
use crate::theme::space;

#[derive(Default)]
pub struct Settings {
    tab: Tab,
    /// The time of day for new recommendations, typed but not saved.
    time: Option<Time>,
}

#[derive(Clone, Copy, Default, PartialEq)]
enum Tab {
    #[default]
    Options,
    Look,
    Library,
    Accounts,
    Phone,
    More,
}

impl Settings {
    pub fn show(&mut self, ui: &mut Ui<'_>, model: &mut Model) {
        header(ui, "Settings", "Changes are saved at once. What has a button “Save” waits for it.");
        let tabs = [
            (Tab::Options, "Options"),
            (Tab::Look, "Look"),
            (Tab::Library, "Library"),
            (Tab::Accounts, "Accounts"),
            (Tab::Phone, "Phone"),
            (Tab::More, "Advanced"),
        ];
        ui.tabs(&mut self.tab, &tabs).line();
        if self.tab == Tab::Look {
            ui.key(self.tab as u8, |ui| {
                ui.scroll().fill().gap(space::LARGE).children(|ui| look::show(ui, model));
            });
            return;
        }
        let Model { shared, settings, window, daily, counting, setup, phone, .. } = model;
        if settings.config.is_new() {
            shared.read(
                ui,
                &mut settings.config,
                |model| &mut model.settings.config,
                args!["config", "show"],
            );
        }
        ui.key(self.tab as u8, |ui| {
            ui.scroll().fill().gap(space::LARGE).children(|ui| match self.tab {
                Tab::Options => {
                    window_options(ui, &mut window.state.when_closed);
                    self.described(ui, shared, settings, (daily, counting));
                }
                Tab::More => {
                    self.described(ui, shared, settings, (daily, counting));
                    others(ui, shared, &settings.config);
                }
                Tab::Look => {}
                Tab::Library => library::show(ui, shared, setup),
                Tab::Accounts => accounts::show(ui, shared, &mut settings.accounts),
                Tab::Phone => phone::show(ui, shared, phone, &mut settings.drafts),
            });
        });
    }

    /// What musicctl describes, for this tab.
    fn described(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        settings: &mut config::Settings,
        (daily, counting): (&mut Daily, &mut Counting),
    ) {
        let shown = |key: &str| {
            shared.options.value.as_ref().is_some_and(|options| options.shows(key, self.tab == Tab::More))
        };
        if let Some(wrong) = settings.drafts.wrong.as_ref().filter(|wrong| !shown(&wrong.why.setting)) {
            problem(ui, &wrong.why.text);
        }
        let around = options::Around { daily, counting, time: &mut self.time };
        if options::show(ui, shared, &mut settings.drafts, around, self.tab == Tab::More) {
            self.tab = Tab::Library;
        }
    }

    pub fn show_look(&mut self) {
        self.tab = Tab::Look;
    }

    pub fn show_library(&mut self) {
        self.tab = Tab::Library;
    }

    /// Opens the tab that has `setting`.
    pub fn show_setting(&mut self, setting: Option<&Setting>) {
        self.tab = match setting {
            Some(setting) if setting.group == PHONE => Tab::Phone,
            Some(setting) if setting.group == LOOK => Tab::Look,
            Some(setting) if setting.advanced => Tab::More,
            _ => Tab::Options,
        };
    }

    pub fn show_accounts(&mut self) {
        self.tab = Tab::Accounts;
    }
}

/// Rules of smart playlists have a page of their own.
const SMART: &str = "smart.";

/// The values of the config file that musicctl does not describe, such as those of a plugin.
fn others(ui: &mut Ui<'_>, shared: &Shared, config: &Loaded<Value>) {
    let Some(options) = &shared.options.value else { return };
    let values = config.value.iter().flat_map(|config| flatten("", config));
    let is_other = |key: &str| options.get(key).is_none() && !key.starts_with(SMART);
    let values: Vec<_> = values.filter(|(key, _)| is_other(key)).collect();
    if values.is_empty() {
        return;
    }
    section(ui, "Other values in the config file", "musicctl does not know what they mean.", |ui| {
        ui.description_list().children(|list| {
            for (key, value) in values {
                list.key(&key, |list| list.item(&key).text(value));
            }
        });
    });
}
