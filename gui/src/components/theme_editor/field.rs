//! One thing that a theme can change, with a widget for its kind.

use cpui::{IconName, Ui};
use serde_json::Value;

use crate::components::colour_field::{accent_field, colour_field};
use crate::look::Unreadable;
use crate::state::themes::{Field, FieldKind};
use crate::theme::{self, grown, size, space};

/// `origin` is what it can go back to, and `instead` what is drawn as this colour is hard to see. Returns the new
/// value.
pub fn field_row(
    ui: &mut Ui<'_>,
    field: &Field,
    (value, origin): (&Value, Option<&Value>),
    (unreadable, instead): (&[&Unreadable], Option<&str>),
) -> Option<Value> {
    let mut changed = None;
    let labelled = ui.field(&field.label);
    let labelled = if field.help.is_empty() { labelled } else { labelled.description(&field.help) };
    labelled.children(|ui| {
        ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
            changed = widget(ui, field, value, origin);
            if let Some(origin) = origin.filter(|origin| *origin != value) {
                let back = ui.button("Back").icon(IconName::Undo).ghost().small();
                let back =
                    back.aria_label(format_args!("{}: as in the theme it was copied from", field.label));
                if back.tooltip("As in the theme it was copied from").clicked() {
                    changed = Some(origin.clone());
                }
            }
        });
        if let Some(colour) = instead {
            corrected(ui, colour);
            return;
        }
        for (place, pair) in unreadable.iter().enumerate() {
            ui.key(place, |ui| {
                ui.alert(format_args!("{} is hard to read", pair.words)).warning();
            });
        }
    });
    changed
}

/// Says that it is drawn as `colour`, with a sample of that.
fn corrected(ui: &mut Ui<'_>, colour: &str) {
    ui.row().gap(space::SMALL).items_center().children(|ui| {
        if let Some(sample) = theme::colour(colour) {
            let t = ui.theme();
            let side = size::SAMPLE;
            ui.stack().size(side, side).rounded(t.radius_sm).bg(sample).border(1, t.border).children(|_| {});
        }
        ui.text(format_args!("Drawn as {colour}, as yours would be hard to see")).muted().text_sm();
    });
}

fn widget(ui: &mut Ui<'_>, field: &Field, value: &Value, origin: Option<&Value>) -> Option<Value> {
    let word = value.as_str().unwrap_or_default();
    match field.kind {
        FieldKind::Colour => colour_field(ui, &field.label, word).map(Value::from),
        FieldKind::Accent => accent_field(ui, &field.label, word, &first_colour(ui, origin)).map(Value::from),
        FieldKind::Number => number(ui, field, value.as_i64()?).map(Value::from),
        FieldKind::Choice => choice(ui, field, word).map(Value::from),
        FieldKind::Unknown => {
            ui.text(value).muted();
            None
        }
    }
}

/// The own accent at first: that of the origin if it has one, or the one that is seen now.
fn first_colour(ui: &Ui<'_>, origin: Option<&Value>) -> String {
    let of_origin = origin.and_then(Value::as_str).filter(|word| theme::colour(word).is_some());
    of_origin.map_or_else(|| theme::written(ui.theme().accent), str::to_owned)
}

fn number(ui: &mut Ui<'_>, field: &Field, value: i64) -> Option<i64> {
    let (mut chosen, range) = (value, field.min..=field.max);
    let width = grown(&ui.theme(), size::INPUT_CHOICE);
    let slid = ui.slider(&mut chosen, range.clone()).aria_label(&field.label).w(width).changed();
    let typed = ui.number_input(&mut chosen, range).aria_label(format_args!("{} as a number", field.label));
    let typed = typed.w(size::INPUT_NUMBER).changed();
    (slid || typed).then_some(chosen)
}

fn choice(ui: &mut Ui<'_>, field: &Field, value: &str) -> Option<String> {
    let mut chosen = value.to_owned();
    let items: Vec<_> = field.choices.iter().map(|it| (it.value.clone(), it.label.clone())).collect();
    let width = grown(&ui.theme(), size::INPUT_CHOICE);
    ui.select(&mut chosen, &items).aria_label(&field.label).w(width).changed().then_some(chosen)
}
