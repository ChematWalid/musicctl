//! The way through chapters: before and after, and a dot for each to jump to it.

use cpui::accesskit::Role;
use cpui::{IconName, Rect, Ui};

use super::pressable::Pressable;
use crate::theme::{size, space};

/// The chapters called `names`, of which the one at `open` is shown. Returns the one to go to.
pub fn chapter_line(ui: &mut Ui<'_>, names: &[&str], open: usize) -> Option<usize> {
    let mut chosen = None;
    ui.row().w_fill().gap(space::SMALL).items_center().justify_center().children(|ui| {
        let before = ui.button("Previous chapter").icon(IconName::ChevronLeft).icon_only().ghost().large();
        if before.disabled(open == 0).tooltip("Previous chapter (←)").clicked() {
            chosen = Some(open - 1);
        }
        ui.row().items_center().children(|ui| {
            for (i, name) in names.iter().enumerate() {
                chosen = ui.key(i, |ui| dot(ui, name, (i, names.len()), i == open)).or(chosen);
            }
        });
        let next = ui.button("Next chapter").icon(IconName::ChevronRight).icon_only().outline().large();
        if next.disabled(open + 1 == names.len()).tooltip("Next chapter (→)").clicked() {
            chosen = Some(open + 1);
        }
    });
    chosen
}

fn dot(ui: &mut Ui<'_>, name: &str, (i, count): (usize, usize), open: bool) -> Option<usize> {
    let about = format!("{} of {count}{}", i + 1, if open { ", shown now" } else { "" });
    let dot = Pressable { role: Role::Button, name, about: &about, height: size::HIT, chosen: false };
    let pressed = ui.column().w(size::CHAPTER_HIT).children(|ui| {
        dot.show(ui, |ui| {
            ui.canvas(size::CHAPTER_HIT, size::HIT).pointer_events_none().paint(|p| {
                let (w, h) = p.size();
                let t = *p.theme();
                // The open one is longer too: not only another colour.
                let long = if open { size::CHAPTER_DOT * 2.5 } else { size::CHAPTER_DOT };
                let place =
                    Rect::new((w - long) / 2.0, (h - size::CHAPTER_DOT) / 2.0, long, size::CHAPTER_DOT);
                p.rounded(place, size::CHAPTER_DOT / 2.0, if open { t.accent } else { t.border_strong });
            });
        })
    });
    ui.tooltip(&pressed.whole, name);
    pressed.used.then_some(i)
}
