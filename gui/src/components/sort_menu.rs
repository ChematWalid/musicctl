//! A button that says how a list is sorted, with a menu to sort it differently. It knows nothing of
//! what is in the list.

use cpui::{IconName, Ui};

use crate::components::own_keys::take_keys;
use crate::theme::{grown, size};

/// One way to sort.
pub struct SortOption<K> {
    pub key: K,
    pub name: &'static str,
    /// What it is good for, where the name does not say it.
    pub about: Option<&'static str>,
    /// Both directions in words, the usual one first; `None` if it has only one.
    pub directions: Option<[&'static str; 2]>,
}

/// `chosen` is the key and whether it is reversed, `descending` whether the highest value is on top.
/// Returns what was chosen instead.
pub fn sort_menu<K: Copy + PartialEq>(
    ui: &mut Ui<'_>,
    options: &[SortOption<K>],
    chosen: (K, bool),
    descending: bool,
) -> Option<(K, bool)> {
    let (key, reversed) = chosen;
    let now = options.iter().find(|option| option.key == key)?;
    let width = grown(&ui.theme(), size::SORT_BUTTON);
    let button = ui.button(format_args!("Sort: {}", now.name)).outline().w(width);
    let button = match now.directions {
        Some(directions) => button
            .icon(if descending { IconName::ArrowDown } else { IconName::ArrowUp })
            .tooltip(directions[usize::from(reversed)])
            .aria_label(format_args!("Sort: {}, {}", now.name, directions[usize::from(reversed)])),
        None => button.icon(IconName::Sort),
    };
    let button = button.response();
    let mut choice = None;
    ui.dropdown_menu(&button).children(|ui| {
        take_keys();
        for option in options {
            let item = ui.menu_item(option.name).checked(option.key == key);
            let item = if let Some(about) = option.about { item.description(about) } else { item };
            if item.clicked() && option.key != key {
                choice = Some((option.key, false));
            }
        }
        if let Some(directions) = now.directions {
            ui.menu_separator();
            for (text, other) in directions.into_iter().zip([false, true]) {
                if ui.menu_item(text).checked(other == reversed).clicked() && other != reversed {
                    choice = Some((key, other));
                }
            }
        }
    });
    choice
}
