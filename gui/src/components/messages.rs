//! The short messages below a page. The page gets lower for them, so none lies on what somebody wants to read or press.

use cpui::accesskit::Role;
use cpui::{Color, IconName, Theme, Tone, Ui};

use crate::state::message::{Message, follow_messages};
use crate::theme::{size, space};

/// As many are seen; the older ones come back when these are closed.
const SEEN: usize = 2;
/// In a window that is lower than this only one is seen: two leave too little of the page.
const LOW: f32 = 600.0;
const CLOSE: &str = "Close the message";

/// `behind` says that a dialog is in front of them.
pub fn messages(ui: &mut Ui<'_>, behind: bool) {
    let room = if ui.window_size().1 < LOW { 1 } else { SEEN };
    follow_messages(ui, room, behind, |ui, seen| {
        if seen.is_empty() {
            return Vec::new();
        }
        let around =
            ui.column().w_fill().px(space::PAGE).pt(space::SMALL).pb(space::MEDIUM).gap(space::SMALL);
        around.children(|ui| {
            let closed = seen.iter_mut().filter_map(|it| ui.key(it.key, |ui| card(ui, it)).then_some(it.key));
            closed.collect()
        })
    });
}

/// Returns whether it was closed.
fn card(ui: &mut Ui<'_>, message: &mut Message) -> bool {
    let theme = ui.theme();
    let (icon, colour) = sign(message.tone, &theme);
    let row = ui.row().w_fill().px(space::MEDIUM).py(space::SMALL).gap(space::MEDIUM).items_center();
    let row = row.bg(theme.surface).border(1, theme.border).rounded(theme.radius_lg);
    let ((closed, focused), card) = row.children_with_response(|ui| {
        ui.icon(icon).text_color(colour);
        words(ui, message);
        let action = message.action.as_ref().map(|(name, press)| {
            let button = ui.button(name).outline().small().response();
            if button.clicked() {
                press(ui);
            }
            button
        });
        let close =
            ui.button(CLOSE).icon(IconName::Close).icon_only().ghost().small().tooltip(CLOSE).response();
        let buttons = [Some(close), action];
        let any = |is: fn(&cpui::Response) -> bool| buttons.iter().flatten().any(is);
        (any(|it| it.clicked()), any(|it| it.focused()))
    });
    if card.hovered() || focused {
        message.hold();
    }
    closed
}

fn words(ui: &mut Ui<'_>, message: &Message) {
    ui.column().w_fill().gap(space::HAIR).children(|ui| {
        ui.text(&message.title).w_fill().aria_role(Role::Status).aria_label(&message.title);
        if !message.description.is_empty() {
            ui.scroll().w_fill().max_h(size::RESULT_MAX).children(|ui| {
                ui.text(&message.description).text_sm().muted().w_fill();
            });
        }
    });
}

fn sign(tone: Tone, theme: &Theme) -> (IconName, Color) {
    match tone {
        Tone::Success => (IconName::Success, theme.success),
        Tone::Warning => (IconName::Warning, theme.warning),
        Tone::Danger => (IconName::Error, theme.danger),
        _ => (IconName::Info, theme.muted_foreground),
    }
}
