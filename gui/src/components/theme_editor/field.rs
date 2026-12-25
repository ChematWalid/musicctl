//! One thing that a theme can change, with a widget for its kind.

use cpui::{IconName, Ui};
use serde_json::Value;

use crate::components::colour_field::{accent_field, colour_field, focus_first};
use crate::look::Unreadable;
use crate::state::themes::{Field, FieldKind};
use crate::theme::{self, grown, size, space};

/// `origin` is what it can go back to, and `instead` what is drawn as this colour is hard to see. Returns the new
/// value. The `first` field gets the keyboard, once.
pub fn field_row(
    ui: &mut Ui<'_>,
    field: &Field,
    (value, origin): (&Value, Option<&Value>),
    (unreadable, instead): (&[&Unreadable], Option<&str>),
    first: &mut bool,
) -> Option<Value> {
    let mut changed = None;
    let labelled = ui.field(&field.label);
    let labelled = if field.help.is_empty() { labelled } else { labelled.description(&field.help) };
    labelled.children(|ui| {
        ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
            changed = widget(ui, field, (value, origin), first);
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

fn widget(
    ui: &mut Ui<'_>,
    field: &Field,
    (value, origin): (&Value, Option<&Value>),
    first: &mut bool,
) -> Option<Value> {
    let word = value.as_str().unwrap_or_default();
    match field.kind {
        FieldKind::Colour => colour_field(ui, &field.label, word, first).map(Value::from),
        FieldKind::Accent => {
            let start = first_colour(ui, origin);
            accent_field(ui, &field.label, (word, &start), first).map(Value::from)
        }
        FieldKind::Number => number(ui, field, value.as_i64()?, first).map(Value::from),
        FieldKind::Choice => choice(ui, field, word, first).map(Value::from),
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

fn number(ui: &mut Ui<'_>, field: &Field, value: i64, first: &mut bool) -> Option<i64> {
    let mut slid = value;
    let width = grown(&ui.theme(), size::INPUT_CHOICE);
    let slider = ui.slider(&mut slid, field.min..=field.max).aria_label(&field.label).w(width).response();
    focus_first(ui, first, &slider);
    typed(ui, field, value).or(slider.changed().then_some(slid))
}

/// The number as text beside the slider, whose arrows go step by step. While it is typed it may be none, or too large.
fn typed(ui: &mut Ui<'_>, field: &Field, value: i64) -> Option<i64> {
    let kept = ui.local("typed", || None::<String>);
    let mut text = kept.unwrap_or_else(|| value.to_string());
    let width = grown(&ui.theme(), size::INPUT_NUMBER);
    let input = ui.text_input(&mut text).aria_label(format_args!("{} as a number", field.label));
    let about = format!("From {} to {}", field.min, field.max);
    let input = input.w(width).tooltip(about).response();
    let typing = input.focused();
    let found = text.trim().parse().ok().filter(|found| (field.min..=field.max).contains(found));
    ui.local_mut("typed", || None, |kept| *kept = typing.then_some(text));
    found.filter(|_| input.changed())
}

fn choice(ui: &mut Ui<'_>, field: &Field, value: &str, first: &mut bool) -> Option<String> {
    let mut chosen = value.to_owned();
    let items: Vec<_> = field.choices.iter().map(|it| (it.value.clone(), it.label.clone())).collect();
    let width = grown(&ui.theme(), size::INPUT_CHOICE);
    let select = ui.select(&mut chosen, &items).aria_label(&field.label).w(width).response();
    focus_first(ui, first, &select);
    select.changed().then_some(chosen)
}
