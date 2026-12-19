//! A playlist that fills itself.

use cpui::Ui;

use super::loaded::loaded;
use crate::state::loaded::Loaded;
use crate::state::smart::{Preview, Rule};
use crate::text::count_tracks;
use crate::theme::space;

/// Most tracks that a preview names.
const PREVIEW_LIMIT: usize = 50;

#[derive(Clone, Copy)]
pub enum RuleEvent {
    /// Show the playlist.
    Open,
    /// Show which tracks the rule finds now.
    Preview,
    Rebuild,
}

/// `preview` is there when it was asked for.
pub fn smart_rule_card(ui: &mut Ui<'_>, rule: &Rule, preview: Option<&Loaded<Preview>>) -> Option<RuleEvent> {
    let mut event = None;
    ui.card().w_fill().children(|ui| {
        ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
            ui.column().w_fill().gap(space::HAIR).children(|ui| {
                ui.text(&rule.name).font_medium().truncate().w_fill();
                ui.text(rule.describe()).muted().text_sm();
            });
            for (text, chosen) in
                [("Open", RuleEvent::Open), ("Preview", RuleEvent::Preview), ("Rebuild", RuleEvent::Rebuild)]
            {
                let label = format!("{text} {}", rule.name);
                if ui.button(text).outline().small().aria_label(label).clicked() {
                    event = Some(chosen);
                }
            }
        });
        if let Some(preview) = preview {
            loaded(ui, preview, |ui, found| {
                let labels = found.values().next().map_or(&[][..], Vec::as_slice);
                ui.text(format_args!("{} now", count_tracks(labels.len()))).muted();
                for label in labels.iter().take(PREVIEW_LIMIT) {
                    ui.text(label).text_sm().truncate().w_fill();
                }
                if labels.len() > PREVIEW_LIMIT {
                    ui.text(format_args!("and {} more", labels.len() - PREVIEW_LIMIT)).muted();
                }
            });
        }
    });
    event
}
