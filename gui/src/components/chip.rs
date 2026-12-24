//! A name to choose, one of several that can be chosen together.

use cpui::{IconName, Theme, Ui};

/// Filled with the accent and with a check mark once it is `chosen`: it is not told by colour alone. The mark
/// has its place before that too, so that nothing moves under the pointer. Returns whether it was used.
pub fn chip(ui: &mut Ui<'_>, name: &str, chosen: bool) -> bool {
    let t = ui.theme();
    let filled = Theme { secondary: t.accent, foreground: t.accent_foreground, border_strong: t.accent, ..t };
    let (theme, icon) = if chosen { (filled, IconName::Check) } else { (t, IconName::Plus) };
    let mut on = chosen;
    ui.with_theme(theme, |ui| ui.toggle(&mut on, name).icon(icon).outline().changed())
}
