//! Where something led to in Settings: it is marked, in sight, and has the keyboard.

use cpui::accesskit::Role;
use cpui::{Sizing, Ui};

use crate::state::model::Model;
use crate::theme::space;

/// Whether something leads to one of `items` now, which has to be in sight for it.
pub fn is_coming(model: &Model, items: &[&str]) -> bool {
    let sought = model.settings.shown.sought.as_ref();
    sought.is_some_and(|sought| !sought.is_seen && items.contains(&&*sought.item))
}

/// Draws `content`, which shows `items`: keys of settings and names of parts.
pub fn place(
    ui: &mut Ui<'_>,
    model: &mut Model,
    items: &[&str],
    content: impl FnOnce(&mut Ui<'_>, &mut Model),
) {
    let place = ui.column().w_fill().gap(space::SMALL);
    let (is_new, place) = place.children_with_response(|ui| {
        let is_new = mark(ui, model, items);
        content(ui, model);
        is_new
    });
    if is_new {
        ui.scroll_into_view(&place);
    }
}

/// A line, if something led to one of `items`. It has the keyboard first, so that Tab goes on from there.
///
/// Returns whether it is there for the first time.
pub fn mark(ui: &mut Ui<'_>, model: &mut Model, items: &[&str]) -> bool {
    let Model { shared, settings, .. } = model;
    let sought = settings.shown.sought.as_mut().filter(|sought| items.contains(&&*sought.item));
    let Some(sought) = sought else { return false };
    let label = shared.options.value.as_ref().and_then(|options| options.label(&sought.item));
    let accent = ui.theme().accent;
    let line = ui.canvas(Sizing::FILL, space::HAIR).focusable().aria_role(Role::Group);
    let line = line.aria_label(label.unwrap_or_default()).paint(move |painter| {
        let (width, height) = painter.size();
        painter.rect(cpui::Rect::new(0.0, 0.0, width, height), accent);
    });
    let is_new = !std::mem::replace(&mut sought.is_seen, true);
    if is_new {
        ui.focus(&line);
    }
    is_new
}
