//! The songs of this computer in an app on the phone.

use cpui::Ui;

use crate::components::loaded::loaded;
use crate::components::phone_settings::{PhoneEvent, phone_apps, phone_login, phone_password, phone_switch};
use crate::state::config::Wrong;
use crate::state::model::Model;
use crate::state::picked::copy;

/// The switch, and why nothing is known: a setting that is wrong has the reason beside it.
pub fn switch(ui: &mut Ui<'_>, model: &mut Model) {
    let Model { shared, phone, settings, .. } = model;
    phone.follow(ui, shared);
    let mut event = None;
    match &phone.status.value {
        Some(status) => event = phone_switch(ui, status, shared.editing),
        None => match phone.status.error.as_ref().filter(|why| !why.setting.is_empty()) {
            Some(why) => {
                let wrong = &mut settings.drafts.wrong;
                wrong.get_or_insert_with(|| Wrong { why: why.clone(), is_seen: true });
            }
            None => loaded(ui, &phone.status, |_, _| {}),
        },
    }
    if let Some(login) = &phone.login {
        event = phone_password(ui, login).or(event);
    }
    phone.forget(ui);
    follow(ui, model, event);
}

pub fn login(ui: &mut Ui<'_>, model: &mut Model) {
    ui.text("Address, user name and password go into the app.").muted().w_fill();
    let status = model.phone.status.value.as_ref();
    let event = status.and_then(|status| phone_login(ui, status, model.shared.editing));
    follow(ui, model, event);
}

pub fn apps(ui: &mut Ui<'_>, model: &mut Model) {
    ui.text("Others for Subsonic or Navidrome may work too.").muted().w_fill();
    let event = model.phone.status.value.as_ref().and_then(|status| phone_apps(ui, status));
    follow(ui, model, event);
}

fn follow(ui: &mut Ui<'_>, model: &mut Model, event: Option<PhoneEvent>) {
    let Model { shared, phone, .. } = model;
    let has_password = phone.status.value.as_ref().is_some_and(|status| status.has_password);
    match event {
        Some(PhoneEvent::Switch(on)) => phone.switch(ui, shared, on),
        Some(PhoneEvent::NewPassword) => shared.ask_for_phone_password(ui, has_password),
        Some(PhoneEvent::Copy(text)) => copy(ui, &text, "Copied"),
        Some(PhoneEvent::Show(page)) => shared.open_url(ui, page),
        None => {}
    }
}
