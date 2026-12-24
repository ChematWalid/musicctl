//! Shuffle, previous, play or pause, next, repeat.

use cpui::{IconName, Theme, Ui};

use super::{PlayerEvent, button, modes};
use crate::components::menus::player::PlayingMenu;
use crate::components::menus::{Spot, menu_on};
use crate::nav::{Command, with_key};
use crate::state::client::State;
use crate::theme::{size, space};

/// The song that plays has this `menu`.
///
/// Its round buttons are as large as what is easily hit. Without a player the bar shows what played last:
/// that can only be played. Previous always works, as it can go to the beginning of the song.
pub fn transport(ui: &mut Ui<'_>, menu: &PlayingMenu<'_>, starting: bool) -> Option<PlayerEvent> {
    let now = menu.now;
    let mut event = None;
    let round = Theme { radius: ui.theme().control_height_lg / 2.0, ..ui.theme() };
    let row = ui.row().gap(space::SMALL).disabled(now.player.is_none() && now.title.is_none() && !starting);
    row.children(|ui| {
        ui.with_theme(round, |ui| {
            event = modes::shuffle(ui, now);
            let runs = now.player.is_some();
            if button(ui, IconName::SkipBack, "Previous", &with_key("Previous", Command::Previous), runs) {
                event = Some(PlayerEvent::Previous);
            }
            let (icon, name) = match now.state {
                _ if starting => (IconName::Play, "Starting…"),
                State::Playing => (IconName::Pause, "Pause"),
                _ => (IconName::Play, "Resume"),
            };
            let toggle = ui.button(name).icon(icon).icon_only().large().primary().loading(starting);
            let toggle = toggle.tooltip(with_key(name, Command::PlayPause)).response();
            if toggle.clicked() {
                event = Some(PlayerEvent::Toggle);
            }
            event = menu_on(ui, Spot::of(&toggle), || menu.menu()).event.or(event.take());
            let last = now.has_next == Some(false);
            let tip = if last { "This is the last song".to_owned() } else { with_key("Next", Command::Next) };
            if button(ui, IconName::SkipForward, "Next", &tip, runs && !last) {
                event = Some(PlayerEvent::Next);
            }
            event = modes::repeat(ui, now).or(event.take());
        });
    });
    event
}
