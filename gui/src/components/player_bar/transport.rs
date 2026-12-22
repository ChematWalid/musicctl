//! Previous, play or pause, next, stop.

use cpui::{IconName, Theme, Ui};

use super::PlayerEvent;
use crate::state::client::{Playback, State};
use crate::theme::{size, space};

pub fn transport(ui: &mut Ui<'_>, now: &Playback) -> Option<PlayerEvent> {
    let mut event = None;
    // Round buttons, as large as what is easily hit.
    let round = Theme { radius: size::HIT / 2.0, ..ui.theme() };
    let row = ui.row().gap(space::SMALL).disabled(now.player.is_none() && now.title.is_none());
    row.children(|ui| {
        ui.with_theme(round, |ui| {
            // As wide as Stop, so that Play is in the middle.
            ui.column().w(size::HIT).children(|_| {});
            // Without a player the bar shows what played last: that can only be played.
            let runs = now.player.is_some();
            // It can always go to the beginning of the song.
            if button(ui, IconName::SkipBack, "Previous", "Previous", runs) {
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
            let last = now.has_next == Some(false);
            let tip = if last { "This is the last song" } else { "Next" };
            if button(ui, IconName::SkipForward, "Next", tip, runs && !last) {
                event = Some(PlayerEvent::Next);
            }
            if button(ui, IconName::Stop, "Stop", "Stop", runs) {
                event = Some(PlayerEvent::Stop);
            }
        });
    });
    event
}

fn button(ui: &mut Ui<'_>, icon: IconName, name: &str, tip: &str, enabled: bool) -> bool {
    let button = ui.button(name).icon(icon).icon_only().large().ghost().disabled(!enabled);
    // With the keyboard too, one can find out why it does nothing.
    button.focusable_when_disabled(true).tooltip(tip).clicked()
}
