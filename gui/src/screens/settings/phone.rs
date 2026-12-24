//! The songs of this computer in an app on the phone.

use cpui::Ui;

use super::options::group;
use crate::components::loaded::loaded;
use crate::components::phone_settings::{PhoneEvent, phone_apps, phone_login, phone_password, phone_switch};
use crate::components::section::section;
use crate::state::config::{Drafts, Wrong};
use crate::state::options::PHONE;
use crate::state::phone::{Phone, Status};
use crate::state::picked::copy;
use crate::state::shared::Shared;
use crate::theme::{size, space};

pub fn show(ui: &mut Ui<'_>, shared: &mut Shared, phone: &mut Phone, drafts: &mut Drafts) {
    phone.follow(ui, shared);
    let mut event = None;
    ui.column().w_fill().max_w(size::FORM).gap(space::LARGE).children(|ui| match &phone.status.value {
        Some(status) => {
            event = parts(ui, shared, status, drafts);
        }
        None => {
            let error = phone.status.error.as_ref();
            if let Some(why) = error.filter(|why| !why.setting.is_empty()) {
                let led_here = drafts.wrong.replace(Wrong { why: why.clone(), is_seen: true });
                group(ui, shared, drafts, PHONE);
                drafts.wrong = led_here;
            } else {
                loaded(ui, &phone.status, |_, _| {});
            }
        }
    });
    if let Some(login) = &phone.login {
        event = phone_password(ui, login).or(event);
    }
    phone.forget(ui);
    let has_password = phone.status.value.as_ref().is_some_and(|status| status.has_password);
    match event {
        Some(PhoneEvent::Switch(on)) => phone.switch(ui, shared, on),
        Some(PhoneEvent::NewPassword) => shared.ask_for_phone_password(ui, has_password),
        Some(PhoneEvent::Copy(text)) => copy(ui, &text, "Copied"),
        Some(PhoneEvent::Show(page)) => shared.open_url(ui, page),
        None => {}
    }
}

fn parts(ui: &mut Ui<'_>, shared: &mut Shared, status: &Status, drafts: &mut Drafts) -> Option<PhoneEvent> {
    let (mut event, busy) = (None, shared.editing);
    section(ui, "Your songs on the phone", "", |ui| event = phone_switch(ui, status, busy));
    if !status.possible && !status.running {
        return event;
    }
    section(ui, "The way to the phone", "", |ui| group(ui, shared, drafts, PHONE));
    let about = "Address, user name and password go into the app.";
    section(ui, "What the app has to know", about, |ui| {
        event = phone_login(ui, status, busy).or(event.take());
    });
    section(ui, "Apps", "Others for Subsonic or Navidrome may work too.", |ui| {
        event = phone_apps(ui, status).or(event.take());
    });
    event
}
