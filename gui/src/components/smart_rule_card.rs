//! A playlist that fills itself.

use cpui::{Font, FontWeight, IconName, Ui};

use super::cover::cover;
use super::cut_text::cut_text;
use crate::state::covers::Art;
use crate::state::smart::Rule;
use crate::text::count_tracks;
use crate::theme::{size, space};

#[derive(Clone, Copy)]
pub enum RuleEvent {
    /// Show the playlist.
    Open,
    Rebuild,
    Edit,
    Delete,
}

/// `art` is the cover of the playlist. While `busy`, the playlist is being filled.
pub fn smart_rule_card(ui: &mut Ui<'_>, rule: &Rule, art: &Art, busy: bool) -> Option<RuleEvent> {
    let mut event = None;
    ui.row().w_fill().py(space::SMALL).gap(space::SMALL).items_center().children(|ui| {
        cover(ui, art, &rule.name, size::COVER_ROW);
        ui.column().w_fill().gap(space::HAIR).children(|ui| {
            ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
                let font = Font::ui(ui.theme().font_size).weight(FontWeight::MEDIUM);
                ui.column().items_start().children(|ui| {
                    cut_text(ui, &rule.name, font, |text| text.font_medium());
                });
                ui.badge(rule.tracks.map_or("Not built yet".into(), count_tracks));
            });
            ui.text(rule.describe()).muted().text_sm().w_fill();
        });
        let built = rule.tracks.is_some();
        let mut button = |text: &str, icon, off, chosen| {
            let label = format!("{text} {}", rule.name);
            let button = ui.button(text).icon(icon).outline().small().disabled(off).aria_label(label);
            if button.clicked() {
                event = Some(chosen);
            }
        };
        let open = if built { "Open" } else { "Build and open" };
        button(open, IconName::Music, busy && !built, RuleEvent::Open);
        if built {
            button("Rebuild", IconName::Refresh, busy, RuleEvent::Rebuild);
        }
        button("Edit", IconName::Edit, false, RuleEvent::Edit);
        let delete = ui.button("Delete").icon(IconName::Trash).icon_only().ghost().small().disabled(busy);
        if delete.tooltip("Delete…").aria_label(format_args!("Delete {}", rule.name)).clicked() {
            event = Some(RuleEvent::Delete);
        }
    });
    event
}
