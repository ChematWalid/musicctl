//! A colour to choose, in the colour picker or as `#rrggbb`.

use cpui::{Response, Ui};

use crate::theme::{colour, written};

/// Gives the keyboard to `field` if somebody waits for the `first` that can have it.
pub fn focus_first(ui: &mut Ui<'_>, first: &mut bool, field: &Response) {
    if std::mem::take(first) {
        ui.focus(field);
    }
}

/// Shows `value`, which has the name `label` for a screen reader. Returns another one while somebody chooses it.
pub fn colour_field(ui: &mut Ui<'_>, label: &str, value: &str, first: &mut bool) -> Option<String> {
    let mut chosen = colour(value)?;
    let picker = ui.color_picker(&mut chosen).aria_label(label).response();
    focus_first(ui, first, &picker);
    picker.changed().then(|| written(chosen))
}

/// The same for a colour that may be that of the cover: `cover` stands for that, and `start` is the first own one.
pub fn accent_field(
    ui: &mut Ui<'_>,
    label: &str,
    (value, start): (&str, &str),
    first: &mut bool,
) -> Option<String> {
    let mut of_cover = colour(value).is_none();
    let choices = [(true, "Of the cover"), (false, "Always the same")];
    let field = ui.select(&mut of_cover, &choices).aria_label(format_args!("{label}: where it comes from"));
    let field = field.response();
    focus_first(ui, first, &field);
    if field.changed() {
        return Some(if of_cover { crate::look::COVER } else { start }.to_owned());
    }
    if of_cover { None } else { colour_field(ui, label, value, first) }
}
