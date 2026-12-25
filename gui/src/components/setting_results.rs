//! What a search in Settings found: each line leads to the setting.

use cpui::accesskit::Role;
use cpui::{IconName, Ui};

use super::empty::empty_with;
use super::pressable::Pressable;
use crate::state::setting_groups::Found;
use crate::theme::{grown_by_text, size, space};

/// `enter` puts the keyboard on the first one. Returns the one that was chosen.
pub fn setting_results<'a>(
    ui: &mut Ui<'_>,
    found: &'a [Found],
    words: &str,
    enter: bool,
) -> Option<&'a Found> {
    if found.is_empty() {
        let title = format!("No setting is found by “{words}”");
        empty_with(
            ui,
            IconName::Search,
            &title,
            "Another word may find it, or look into the groups.",
            |_| {},
        );
        return None;
    }
    let count = if found.len() == 1 { "1 setting".to_owned() } else { format!("{} settings", found.len()) };
    ui.text(&count).muted().text_sm();
    let height = grown_by_text(&ui.theme(), size::TWO_LINES) + space::MEDIUM;
    let mut chosen = None;
    ui.column().w_fill().gap(space::HAIR).children(|ui| {
        for (i, it) in found.iter().enumerate() {
            let row =
                Pressable { role: Role::Link, name: &it.label, about: &it.place, height, chosen: false };
            let row = ui.key(i, |ui| row.show(ui, |ui| line(ui, it, height)));
            if row.used {
                chosen = Some(it);
            }
            if enter && i == 0 {
                ui.focus(&row.keys);
            }
        }
    });
    chosen
}

fn line(ui: &mut Ui<'_>, it: &Found, height: f32) {
    let words = ui.column().w_fill().h(height).px(space::SMALL).gap(space::HAIR).justify_center();
    words.children(|ui| {
        ui.text(&it.label).font_medium().truncate();
        ui.text(&it.place).muted().text_sm().truncate();
    });
}
