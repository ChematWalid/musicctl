//! Previous, play or pause, next, stop.

use cpui::{IconName, Theme, Ui};

use super::PlayerEvent;
use crate::state::client::{Playback, State};
use crate::theme::{size, space};

pub fn transport(ui: &mut Ui<'_>, now: &Playback) -> Option<PlayerEvent> {
    let mut event = None;
    // Round buttons, as large as what is easily hit.
    let round = Theme { radius: size::HIT / 2.0, ..ui.theme() };
    let row = ui.row().gap(space::SMALL).disabled(now.player.is_none());
    row.children(|ui| {
        ui.with_theme(round, |ui| {
            // As wide as Stop, so that Play is in the middle.
            ui.column().w(size::HIT).children(|_| {});
            if button(ui, IconName::SkipBack, "Previous") {
                event = Some(PlayerEvent::Previous);
            }
            let (icon, name) = match now.state {
                State::Playing => (IconName::Pause, "Pause"),
                _ => (IconName::Play, "Resume"),
            };
            let toggle = ui.button(name).icon(icon).icon_only().large().primary();
            if toggle.tooltip(format_args!("{name} (Ctrl+P)")).clicked() {
                event = Some(PlayerEvent::Toggle);
            }
            if button(ui, IconName::SkipForward, "Next") {
                event = Some(PlayerEvent::Next);
            }
            if button(ui, IconName::Stop, "Stop") {
                event = Some(PlayerEvent::Stop);
            }
        });
    });
    event
}

fn button(ui: &mut Ui<'_>, icon: IconName, name: &str) -> bool {
    ui.button(name).icon(icon).icon_only().large().ghost().tooltip(name).clicked()
}
