//! The config file and the logins. One module per tab.

pub mod accounts;
pub mod library;
mod options;

use cpui::{IconName, Time, Ui};
use serde_json::Value;

use self::options::window_options;
use crate::args;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::state::config::{self, flatten};
use crate::state::counting::Counting;
use crate::state::daily::Daily;
use crate::state::loaded::Loaded;
use crate::state::setup::Setup;
use crate::state::shared::Shared;
use crate::state::window::Window;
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
    Library,
    Accounts,
    Other,
}

/// What the page shows besides the config file.
pub struct Around<'a> {
    /// It keeps some settings itself.
    pub window: &'a mut Window,
    pub daily: &'a mut Daily,
    pub counting: &'a mut Counting,
    pub setup: &'a mut Setup,
}

impl Settings {
    pub fn show(
        &mut self,
        ui: &mut Ui<'_>,
        shared: &mut Shared,
        settings: &mut config::Settings,
        Around { window, daily, counting, setup }: Around<'_>,
    ) {
        header(ui, "Settings", "Changes are saved in musicctl's config file at once.");
        let tabs = [
            (Tab::Options, "Options"),
            (Tab::Library, "Library"),
            (Tab::Accounts, "Accounts"),
            (Tab::Other, "Whole config file"),
        ];
        ui.tabs(&mut self.tab, &tabs).line();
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
                    let time = &mut self.time;
                    options::show(ui, shared, settings, options::Around { daily, counting, time });
                }
                Tab::Library => library::show(ui, shared, setup),
                Tab::Accounts => accounts::show(ui, shared, &mut settings.accounts),
                Tab::Other => other(ui, shared, &settings.config),
            });
        });
    }

    pub fn show_accounts(&mut self) {
        self.tab = Tab::Accounts;
    }
}

/// Every key of the config file.
fn other(ui: &mut Ui<'_>, shared: &mut Shared, config: &Loaded<Value>) {
    ui.text("Everything that can be set, also what is rarely needed. Change it here by its name, or in the file itself.").muted().w_fill();
    if ui.button("Set a key…").icon(IconName::Edit).outline().clicked() {
        shared.set_typed_key(ui);
    }
    loaded(ui, config, |ui, config| {
        ui.description_list().children(|list| {
            for (key, value) in flatten("", config) {
                list.key(&key, |list| list.item(&key).text(value));
            }
        });
    });
}
