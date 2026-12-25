//! All that a theme can change, drawn from the table of musicctl. The GUI itself shows how it looks.

mod field;
mod head;

use cpui::Ui;
use serde_json::Value;

use self::field::field_row;
pub use self::head::{HeadEvent, editor_head};
use crate::look::{Side, Unreadable, Values};
use crate::state::themes::{Field, FieldKind};
use crate::theme::{grown, size, space};

/// The fields of a theme on one side, light or dark.
pub struct ThemeFields<'a> {
    pub fields: &'a [Field],
    pub values: &'a Values,
    /// What each can go back to.
    pub origin: &'a Values,
    pub unreadable: &'a [Unreadable],
    /// The colours that are drawn instead of some of these.
    pub corrected: Option<&'a Values>,
    pub side: Side,
}

impl ThemeFields<'_> {
    /// Returns the key that was changed, with its new value. The `first` field gets the keyboard if that is true.
    pub fn show(&self, ui: &mut Ui<'_>, first: &mut bool) -> Option<(String, Value)> {
        let mut groups: Vec<&str> = Vec::new();
        for field in self.fields {
            if !groups.contains(&field.group.as_str()) {
                groups.push(&field.group);
            }
        }
        let mut changed = None;
        ui.column().w_fill().max_w(size::EDITOR).gap(space::LARGE).children(|ui| {
            for group in groups {
                let event = ui.key(group, |ui| self.group(ui, group, first));
                changed = event.or(changed.take());
            }
        });
        changed
    }

    fn group(&self, ui: &mut Ui<'_>, group: &str, first: &mut bool) -> Option<(String, Value)> {
        let of_group = |more: bool| self.fields.iter().filter(move |it| it.group == group && it.more == more);
        ui.heading(group);
        let usual = self.rows(ui, &of_group(false).collect::<Vec<_>>(), first);
        if of_group(true).next().is_none() {
            return usual;
        }
        let title = format!("More {}", group.to_lowercase());
        let more =
            ui.collapsible(title).children(|ui| self.rows(ui, &of_group(true).collect::<Vec<_>>(), first));
        usual.or(more.flatten())
    }

    /// Beside each other where there is room.
    fn rows(&self, ui: &mut Ui<'_>, fields: &[&Field], first: &mut bool) -> Option<(String, Value)> {
        let is_wide = fields.iter().any(|field| field.kind == FieldKind::Number);
        let least = grown(&ui.theme(), if is_wide { size::FIELD_WIDE } else { size::FIELD });
        ui.grid(least).w_fill().gap(space::LARGE).children(|ui| self.cells(ui, fields, first))
    }

    fn cells(&self, ui: &mut Ui<'_>, fields: &[&Field], first: &mut bool) -> Option<(String, Value)> {
        let mut changed = None;
        for field in fields {
            let Some(key) = field.key(self.side) else { continue };
            let Some(value) = self.values.get(key) else { continue };
            let warnings: Vec<_> = self.unreadable.iter().filter(|it| it.key == key).collect();
            let instead = self.corrected.and_then(|corrected| corrected.get(key)).and_then(Value::as_str);
            let (values, seen) = ((value, self.origin.get(key)), (&warnings[..], instead));
            let row = |ui: &mut Ui<'_>| field_row(ui, field, values, seen, first);
            changed = ui.key(key, row).map(|value| (key.to_owned(), value)).or(changed);
        }
        changed
    }
}
