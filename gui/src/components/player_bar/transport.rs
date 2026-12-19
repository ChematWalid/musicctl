//! Previous, play or pause, next, stop.

use cpui::{IconName, Ui};

use super::PlayerEvent;
use crate::state::client::{Playback, State};
use crate::theme::space;

pub fn transport(ui: &mut Ui<'_>, now: &Playback) -> Option<PlayerEvent> {
    let mut event = None;
    ui.row().gap(space::TIGHT).disabled(now.player.is_none()).children(|ui| {
        if button(ui, IconName::SkipBack, "Previous") {
            event = Some(PlayerEvent::Previous);
        }
        let (icon, name) = match now.state {
            State::Playing => (IconName::Pause, "Pause"),
            _ => (IconName::Play, "Resume"),
        };
        let toggle = ui.button(name).icon(icon).icon_only().primary();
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
    event
}

fn button(ui: &mut Ui<'_>, icon: IconName, name: &str) -> bool {
    ui.button(name).icon(icon).icon_only().ghost().tooltip(name).clicked()
}
