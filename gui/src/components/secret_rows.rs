//! The keys and passwords of services: whether each is set, and how to set it.

use cpui::{IconName, Ui};

use super::dialogs::dialog_buttons;
use super::own_keys::take_keys;
use crate::state::secrets::{Asked, Origin, SECRET, Secret};
use crate::theme::space;

pub enum SecretEvent {
    /// Ask for another value.
    Set(Secret),
    Remove(Secret),
    /// The page where to get it.
    Open(String),
}

pub fn secret_rows(ui: &mut Ui<'_>, secrets: &[Secret]) -> Option<SecretEvent> {
    let mut event = None;
    for secret in secrets {
        event = ui.key(&secret.key, |ui| row(ui, secret)).or(event);
    }
    event
}

fn row(ui: &mut Ui<'_>, secret: &Secret) -> Option<SecretEvent> {
    ui.column().w_fill().gap(space::TIGHT).children(|ui| {
        ui.text(&secret.label).font_medium();
        ui.text(state(secret)).w_fill();
        for about in [&secret.help, &secret.note] {
            if !about.is_empty() {
                ui.text(about).muted().text_sm().w_fill();
            }
        }
        ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| buttons(ui, secret))
    })
}

fn state(secret: &Secret) -> String {
    match secret.origin {
        _ if secret.set.is_none() => "Unknown".to_owned(),
        Origin::Nowhere => "Not set".to_owned(),
        Origin::File => "Set".to_owned(),
        Origin::Config => "Set, in the config file".to_owned(),
        Origin::Environment => {
            format!("Set by {} in the environment, and changed only there", secret.variable)
        }
    }
}

fn buttons(ui: &mut Ui<'_>, secret: &Secret) -> Option<SecretEvent> {
    let label = &secret.label;
    let mut event = None;
    let known = secret.set.is_some();
    if known && secret.origin != Origin::Environment {
        let name = if secret.origin == Origin::Nowhere { "Set…" } else { "Change…" };
        if ui.button(name).outline().aria_label(format!("{name} {label}")).clicked() {
            event = Some(SecretEvent::Set(secret.clone()));
        }
    }
    if !secret.page.is_empty() {
        let get = ui.button("Where to get it").icon(IconName::ExternalLink).ghost();
        if get.aria_label(format!("Where to get it: {label}")).clicked() {
            event = Some(SecretEvent::Open(secret.page.clone()));
        }
    }
    if known
        && secret.in_file
        && ui.button("Remove…").ghost().aria_label(format!("Remove… {label}")).clicked()
    {
        event = Some(SecretEvent::Remove(secret.clone()));
    }
    event
}

/// Asks for a value; returns whether it is to be saved.
pub fn secret_dialog(ui: &mut Ui<'_>, asked: &mut Asked) -> bool {
    let mut answered = false;
    let label = asked.secret.label.clone();
    ui.dialog(SECRET).title(&label).children(|ui| {
        take_keys();
        let typed = ui
            .field(&label)
            .description("It is saved on this computer and not shown again.")
            .children(|ui| {
                ui.key(asked.number, |ui| {
                    let input = ui.text_input(&mut asked.value.0).password();
                    input.aria_label(&label).autofocus().w_fill().submitted()
                })
            });
        let ready = !asked.value.0.trim().is_empty();
        answered = dialog_buttons(ui, SECRET, "Save", ready) || (typed && ready);
    });
    if answered {
        ui.close_dialog(SECRET);
    }
    answered
}
