//! A colour to choose, in the colour picker or as `#rrggbb`.

use cpui::Ui;

use crate::theme::{colour, written};

/// Shows `value`, which has the name `label` for a screen reader. Returns another one while somebody chooses it.
pub fn colour_field(ui: &mut Ui<'_>, label: &str, value: &str) -> Option<String> {
    let mut chosen = colour(value)?;
    ui.color_picker(&mut chosen).aria_label(label).changed().then(|| written(chosen))
}

/// The same for a colour that may be that of the cover: `cover` stands for that, and `start` is the first own one.
pub fn accent_field(ui: &mut Ui<'_>, label: &str, value: &str, start: &str) -> Option<String> {
    let mut of_cover = colour(value).is_none();
    let choices = [(true, "Of the cover"), (false, "Always the same")];
    let field = ui.select(&mut of_cover, &choices).aria_label(format_args!("{label}: where it comes from"));
    let changed = field.changed();
    if changed {
        return Some(if of_cover { crate::look::COVER } else { start }.to_owned());
    }
    if of_cover { None } else { colour_field(ui, label, value) }
}
