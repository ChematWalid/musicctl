//! The songs of this computer on the phone: the switch, what to type into an app there, and the apps.

use cpui::{IconName, Ui};

use super::option_row::option_row;
use super::own_keys::take_keys;
use crate::state::phone::{App, Login, PASSWORD, Reach, Status};
use crate::text::{ago, now};
use crate::theme::space;

/// What the switch is called.
pub const PHONE: &str = "Play on the phone what is on this computer";
/// Where Tailscale is for each system.
const TAILSCALE: &str = "https://tailscale.com/download";

#[derive(Clone, Debug, PartialEq)]
pub enum PhoneEvent {
    Switch(bool),
    NewPassword,
    Copy(String),
    /// A page on the internet.
    Show(String),
}

/// The switch and how it is. Without a system that can run it, only why.
pub fn phone_switch(ui: &mut Ui<'_>, status: &Status, busy: bool) -> Option<PhoneEvent> {
    if !status.possible {
        ui.text(&status.why).muted().w_fill();
        return None;
    }
    let mut on = status.on;
    let changed = ui.switch(&mut on, PHONE).disabled(busy).changed();
    let about = "A music app on the phone gets your songs, playlists, covers and lyrics from here. What you like \
                 or play there counts here. This computer has to be on and awake.";
    ui.text(about).muted().text_sm().w_fill();
    let (icon, words) = match status {
        Status { running: true, .. } => (IconName::Success, "Ready for the phone."),
        Status { on: false, .. } => (IconName::Info, "Off: no phone gets anything from here."),
        status if status.is_starting() => (IconName::Clock, "Starting…"),
        _ => (IconName::Warning, "On, but it does not run."),
    };
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        ui.icon(icon);
        ui.text(words).text_sm().w_fill();
    });
    let stopped = status.on && !status.running && !status.is_starting();
    let again = stopped && ui.button("Start it again").outline().small().disabled(busy).clicked();
    (again || changed).then_some(PhoneEvent::Switch(again || on))
}

/// What an app has to know: address, user and password.
pub fn phone_login(ui: &mut Ui<'_>, status: &Status, busy: bool) -> Option<PhoneEvent> {
    let mut event = match status.reach {
        Reach::Home => home_addresses(ui, &status.addresses),
        Reach::Tailscale => tailscale_steps(ui, status.port()),
    };
    event = with_copy(ui, "User name", &status.user, &status.user).or(event);
    let (about, button) = if status.has_password {
        ("There is one. It is shown only when it is made.", "New password")
    } else {
        ("There is none yet.", "Make a password")
    };
    option_row(ui, "Password", about, |ui| {
        if ui.button(button).outline().disabled(busy).clicked() {
            event = Some(PhoneEvent::NewPassword);
        }
    });
    event
}

fn home_addresses(ui: &mut Ui<'_>, addresses: &[String]) -> Option<PhoneEvent> {
    if addresses.is_empty() {
        option_row(ui, "Address", "This computer is in no network now.", |_| {});
    }
    let mut event = None;
    for address in addresses {
        event = ui.key(address, |ui| with_copy(ui, "Address", address, address)).or(event);
    }
    event
}

/// Its address is known only to Tailscale.
fn tailscale_steps(ui: &mut Ui<'_>, port: &str) -> Option<PhoneEvent> {
    let mut event = None;
    let about = "On this computer and on the phone, with the same account.";
    option_row(ui, "1. Install Tailscale", about, |ui| {
        if ui.button("Get Tailscale").icon(IconName::ExternalLink).outline().clicked() {
            event = Some(PhoneEvent::Show(TAILSCALE.to_owned()));
        }
    });
    let serve = format!("tailscale serve --bg {port}");
    event = with_copy(ui, "2. Run this once on this computer", &serve, &serve).or(event);
    let about = "It begins with https:// and ends with .ts.net. That is what the app has to know.";
    option_row(ui, "3. Take the address that it tells you", about, |_| {});
    event
}

/// A line with a button that copies `text`.
fn with_copy(ui: &mut Ui<'_>, name: &str, about: &str, text: &str) -> Option<PhoneEvent> {
    let mut used = false;
    option_row(ui, name, about, |ui| {
        let copy = ui.button("Copy").icon(IconName::Copy).outline();
        used = copy.aria_label(format_args!("Copy {text}")).clicked();
    });
    used.then(|| PhoneEvent::Copy(text.to_owned()))
}

/// The apps, and which of them was here last.
pub fn phone_apps(ui: &mut Ui<'_>, status: &Status) -> Option<PhoneEvent> {
    let mut event = None;
    for app in &status.apps {
        event = ui.key(&app.name, |ui| app_row(ui, app)).or(event);
    }
    let seen = status.last_seen.as_ref().map(|seen| {
        let when = seen.time().and_then(|time| ago((now() - time).max(0.0)));
        format!("{} was here last, {}.", seen.app, when.unwrap_or_else(|| "some time ago".to_owned()))
    });
    ui.text(seen.as_deref().unwrap_or("No app was here yet.")).muted().text_sm().w_fill();
    if !status.tried_on_phone {
        let honest = "This was tried with what these apps ask for, but not with a real phone yet.";
        ui.text(honest).muted().text_sm().w_fill();
    }
    event
}

fn app_row(ui: &mut Ui<'_>, app: &App) -> Option<PhoneEvent> {
    let mut used = false;
    option_row(ui, &format!("{} for {}", app.name, app.system), &app.hint, |ui| {
        let show = ui.button("Show").icon(IconName::ExternalLink).outline();
        used = show.aria_label(format_args!("Show {}", app.name)).clicked();
    });
    used.then(|| PhoneEvent::Show(app.page.clone()))
}

/// Shows a password that was just made. It is open after `ui.open_dialog(PASSWORD)`.
pub fn phone_password(ui: &mut Ui<'_>, login: &Login) -> Option<PhoneEvent> {
    let mut event = None;
    ui.dialog(PASSWORD).title("Password for the phone").children(|ui| {
        take_keys();
        ui.text("Type both into the app now. The password is not shown again.").w_fill();
        event = with_copy(ui, "User name", &login.user, &login.user);
        ui.row().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
            ui.text(&login.password.0).mono().w_fill().selectable();
            let copy = ui.button("Copy").icon(IconName::Copy).outline().aria_label("Copy the password");
            if copy.clicked() {
                event = Some(PhoneEvent::Copy(login.password.0.clone()));
            }
        });
        ui.row().w_fill().justify_end().children(|ui| {
            if ui.button("Done").primary().clicked() {
                ui.close_dialog(PASSWORD);
            }
        });
    });
    event
}
