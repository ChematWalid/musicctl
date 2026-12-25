//! Turning the playlist of each day on and off, and when it is made.

use cpui::{Time, Ui};

use crate::state::daily::Daily;
use crate::theme::{grown, size, space};

/// What the switch is called.
pub const DAILY: &str = "Make a new playlist each day";

/// What the user chose.
#[derive(Clone, Debug, PartialEq)]
pub enum DailyChange {
    /// At this time of day, `07:30`; `None`: soon after midnight.
    On(Option<String>),
    Off,
}

/// When it is made, as a part of a sentence.
pub fn when(without_timer: bool) -> &'static str {
    if without_timer { "while the GUI is open" } else { "also while the GUI is closed" }
}

/// `typed` is a time that is not saved yet.
pub fn daily_settings(ui: &mut Ui<'_>, daily: &Daily, typed: &mut Option<Time>) -> Option<DailyChange> {
    let mut on = daily.is_on();
    let mut change = None;
    let switch = ui.switch(&mut on, DAILY).disabled(daily.switching);
    if switch.changed() {
        change = Some(if on { DailyChange::On(None) } else { DailyChange::Off });
    }
    let when = when(daily.without_timer());
    let about = format!("Downloads songs that you do not have, based on what you play and like, {when}.");
    ui.text(&about).muted().text_sm().w_fill();
    let Some(timer) = daily.timer.value.as_ref().filter(|timer| timer.enabled) else { return change };
    let saved = timer.at.as_deref().and_then(time);
    let mut chosen = typed.or(saved);
    let label = "Time of day";
    ui.field(label).description("Without one, soon after midnight.").children(|ui| {
        ui.row().gap(space::SMALL).items_center().children(|ui| {
            let width = grown(&ui.theme(), size::INPUT_WORD);
            if ui.time_input(&mut chosen).w(width).aria_label(label).changed() {
                *typed = chosen;
            }
            if let Some(new) = chosen.filter(|_| chosen != saved)
                && ui.button("Save").primary().aria_label("Save the time of day").clicked()
            {
                *typed = None;
                change = Some(DailyChange::On(Some(new.to_string())));
            }
        });
    });
    change
}

/// `07:30` as a time.
fn time(text: &str) -> Option<Time> {
    let (hour, minute) = text.split_once(':')?;
    Time::new(hour.parse().ok()?, minute.parse().ok()?)
}
