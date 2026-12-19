//! Playlists that musicctl fills by rules from its config.

use cpui::{IconName, Ui};

use crate::args;
use crate::components::empty::empty;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::components::smart_rule_card::{RuleEvent, smart_rule_card};
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::state::smart::{Preview, Rule};
use crate::theme::space;

#[derive(Default)]
pub struct Smart {
    rules: Loaded<Vec<Rule>>,
    preview: Loaded<Preview>,
    /// The playlist previewed.
    previewed: String,
}

impl Smart {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        header(ui, "Smart playlists", "They fill themselves by your rules, e.g. “played most this month”.");
        if self.rules.is_new() {
            shared.read(ui, &mut self.rules, |g| &mut g.smart.rules, args!["smart", "list"]);
        }
        let none = self.rules.value.as_ref().is_none_or(Vec::is_empty);
        if !none && ui.button("Rebuild all").icon(IconName::Refresh).primary().clicked() {
            shared.rebuild_all_smart(ui);
        }
        let mut chosen = None;
        ui.scroll().fill().gap(space::SMALL).children(|ui| {
            loaded(ui, &self.rules, |ui, rules| {
                if rules.is_empty() {
                    let about = "Describe them in the config file, in tables named [smart.\"Name\"].";
                    empty(ui, IconName::Star, "No smart playlists", about);
                }
                for rule in rules {
                    let preview = (self.previewed == rule.name).then_some(&self.preview);
                    if let Some(event) = ui.key(&rule.name, |ui| smart_rule_card(ui, rule, preview)) {
                        chosen = Some((rule.name.clone(), event));
                    }
                }
            });
        });
        match chosen {
            Some((name, RuleEvent::Open)) => shared.open_smart(ui, name),
            Some((name, RuleEvent::Preview)) => self.preview(ui, shared, name),
            Some((name, RuleEvent::Rebuild)) => shared.rebuild_smart(ui, name),
            None => {}
        }
    }

    fn preview(&mut self, ui: &Ui<'_>, shared: &mut Shared, name: String) {
        let args = args!["smart", "preview", "--", name.as_str()];
        shared.read_job(ui, format!("Preview {name}"), &mut self.preview, |g| &mut g.smart.preview, args);
        self.previewed = name;
    }
}
