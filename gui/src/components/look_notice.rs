//! What is wrong with the look of the GUI. It has the colours of the usual look, so that it can be read in any theme.

use cpui::{IconName, Ui};

use crate::look::{Look, Side, Unreadable};
use crate::theme::{self, Tint, colour, size, space};

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum LookEvent {
    /// Draw what is hard to read in other colours.
    Correct,
    /// Go back to the usual look.
    Usual,
    /// Leave the colours as they are.
    Leave,
    /// Show where the files of the themes are.
    Folder,
    /// Show all themes.
    Choose,
}

/// How many pairs of colours are named; in a low window only one, as more leave too little of the page.
const NAMED: usize = 3;

/// About colours that are hard to read. `pairs` has at least one.
pub fn unreadable_notice(ui: &mut Ui<'_>, pairs: &[Unreadable], busy: bool) -> Option<LookEvent> {
    let mut event = None;
    let room = if ui.window_size().1 < size::ROOMY_FROM { 1 } else { NAMED };
    frame(ui, |ui| {
        ui.column().w_fill().gap(space::TIGHT).children(|ui| {
            for (place, pair) in pairs.iter().take(room).enumerate() {
                ui.key(place, |ui| named(ui, pair));
            }
            if pairs.len() > room {
                let more = pairs.len() - room;
                ui.text(format_args!("{more} more of this theme")).muted().text_sm();
            }
        });
        ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
            let buttons = [("Correct it", LookEvent::Correct), ("Use the usual look", LookEvent::Usual)];
            for (i, (name, does)) in buttons.into_iter().enumerate() {
                let button = ui.button(name).disabled(busy);
                let button = if i == 0 { button.primary() } else { button.outline() };
                event = button.clicked().then_some(does).or(event);
            }
            event = ui.button("Leave it so").ghost().clicked().then_some(LookEvent::Leave).or(event);
        });
    });
    event
}

/// About a file or a setting that cannot be used.
pub fn look_problem(ui: &mut Ui<'_>, why: &str, busy: bool) -> Option<LookEvent> {
    let mut event = None;
    frame(ui, |ui| {
        let danger = ui.theme().danger;
        ui.row().w_fill().gap(space::SMALL).children(|ui| {
            ui.icon(IconName::Error).text_color(danger);
            ui.text(why).w_fill().selectable();
        });
        ui.flow().w_fill().gap(space::SMALL).children(|ui| {
            let buttons = [
                ("Open the folder", LookEvent::Folder),
                ("Choose another look", LookEvent::Choose),
                ("Use the usual look", LookEvent::Usual),
            ];
            for (name, does) in buttons {
                let waits = busy && does == LookEvent::Usual;
                event = ui.button(name).outline().disabled(waits).clicked().then_some(does).or(event);
            }
        });
    });
    event
}

fn frame(ui: &mut Ui<'_>, content: impl FnOnce(&mut Ui<'_>)) {
    let side = if ui.theme().is_dark() { Side::Dark } else { Side::Light };
    ui.with_theme(theme::themed(&Look::default(), side, Tint::default()), |ui| {
        let t = ui.theme();
        let around = ui.column().w_fill().px(space::PAGE).py(space::MEDIUM).gap(space::SMALL);
        around.bg(t.background).text_color(t.foreground).border(1, t.border_strong).children(content);
    });
}

/// A sample in the two colours, and what they are.
fn named(ui: &mut Ui<'_>, pair: &Unreadable) {
    let radius = ui.theme().radius_sm;
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        if let (Some(front), Some(back)) = (colour(&pair.colours.0), colour(&pair.colours.1)) {
            let sample = ui.row().px(space::SMALL).rounded(radius).bg(back);
            sample.children(|ui| {
                ui.text("Abc").text_color(front);
            });
        }
        ui.text(format_args!("{} is hard to read", pair.words)).w_fill();
    });
}
