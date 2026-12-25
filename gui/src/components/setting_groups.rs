//! The groups of Settings, and the field that searches all of them.

use cpui::{IconName, Key, Response, Ui};

use super::own_keys::keep_keys;
use crate::theme::{grown, size, space};

/// What was asked for in the field.
#[derive(Clone, Copy, PartialEq)]
pub enum SearchKey {
    /// Down: into the results.
    Enter,
    /// Enter: show the best one.
    Show,
}

/// The field for words. The field gives up the keyboard on Escape before it can be asked, so that of the last frame counts.
pub fn setting_search(ui: &mut Ui<'_>, words: &mut String) -> Option<SearchKey> {
    let field = ui.text_input(words).placeholder("Find a setting").aria_label("Find a setting");
    let field = field.icon(IconName::Search).clearable().w_fill().response();
    keep_keys(&field);
    let had_keyboard = ui.local_mut("focused", || false, |had| std::mem::replace(had, field.focused()));
    if had_keyboard && ui.key_pressed(Key::Escape) && !words.is_empty() {
        words.clear();
        ui.focus(&field);
        return None;
    }
    if field.submitted() {
        return Some(SearchKey::Show);
    }
    ui.key_pressed_on(&field, Key::Down).then_some(SearchKey::Enter)
}

/// All groups below each other. Tab stops at the one that is open, else at the first, and the arrows go to the others.
///
/// Each is called differently for a screen reader than the pages in the sidebar, which also has a Library.
pub fn group_list(ui: &mut Ui<'_>, names: &[String], open: &mut String) {
    let before = names.iter().position(|name| name == open);
    let mut rows: Vec<Response> = Vec::new();
    for (i, name) in names.iter().enumerate() {
        let row = ui.sidebar_item(open, name.clone(), name).tab_stop(i == before.unwrap_or(0));
        rows.push(row.aria_label(format_args!("{name} settings")).response());
    }
    let last = names.len().saturating_sub(1);
    let ways = [(Key::Down, 1), (Key::Up, -1), (Key::Home, isize::MIN), (Key::End, isize::MAX)];
    let step = rows.iter().enumerate().find_map(|(i, row)| {
        let (_, by) = ways.iter().find(|(key, _)| ui.key_pressed_on(row, *key))?;
        Some(i.saturating_add_signed(*by).min(last))
    });
    if let Some(to) = step {
        open.clone_from(&names[to]);
        ui.focus(&rows[to]);
        ui.request_repaint();
    }
    let shown = ui.local_mut("shown", || None, |shown| std::mem::replace(shown, before));
    if let Some(at) = before.filter(|_| shown != before) {
        ui.scroll_into_view(&rows[at]);
    }
}

/// The same where there is no room for a list. None is open during a search, which is in all of them.
pub fn group_choice(ui: &mut Ui<'_>, names: &[String], open: &mut String) {
    let all = open.is_empty().then(|| (String::new(), "All groups"));
    let choices: Vec<_> = all.into_iter().chain(names.iter().map(|name| (name.clone(), &**name))).collect();
    let width = grown(&ui.theme(), size::SETTING_GROUPS);
    ui.select(open, &choices).aria_label("Group of settings").w(width);
}

/// Whether a page `width` wide has room for the list beside the settings.
pub fn has_room(ui: &Ui<'_>, width: f32) -> bool {
    let t = ui.theme();
    width >= grown(&t, size::SETTING_GROUPS) + grown(&t, size::SETTINGS_FROM) + 3.0 * space::PAGE
}
