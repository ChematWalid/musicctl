//! Logins to online services.

use cpui::{IconName, Ui};

use crate::components::account_card::{AccountCard, AccountEvent};
use crate::components::loaded::loaded;
use crate::components::secret_rows::{SecretEvent, secret_rows};
use crate::components::section::section;
use crate::nav::Command;
use crate::state::accounts::{Accounts, Login};
use crate::state::shared::Shared;

/// As musicctl calls them, with how to log in. musicctl's own instructions end with a command for the terminal.
const ACCOUNTS: [(&str, AccountCard<'static>); 3] = [
    (
        "spotify",
        AccountCard {
            name: "Spotify",
            about: "For your Liked Songs and private playlists.",
            page: "",
            steps: &[
                "Open the page in the browser and allow access.",
                "The browser then shows an error page. That is expected: copy its whole address.",
                "Come back and choose “Use the clipboard”.",
            ],
            needs_code: true,
            has_playlists: true,
        },
    ),
    (
        "ytmusic",
        AccountCard {
            name: "YouTube Music",
            about: "To push playlists, and to sync your own ones.",
            page: "https://music.youtube.com",
            steps: &[
                "Open the page in a browser where you are logged in to YouTube Music.",
                "Press F12 there and choose the tab “Network”.",
                "Type “browse” into the filter of that tab, then open your library on the page. Requests appear in \
                 the list.",
                "Click one named “browse” with the method POST, and copy its request headers.",
                "Come back and choose “Use the clipboard”.",
            ],
            needs_code: true,
            has_playlists: true,
        },
    ),
    (
        "lastfm",
        AccountCard {
            name: "Last.fm",
            about: "To send what you play.",
            page: "",
            steps: &["Open the page in the browser and allow access.", "Come back and choose “Finish”."],
            needs_code: false,
            has_playlists: false,
        },
    ),
];

pub fn show(ui: &mut Ui<'_>, shared: &mut Shared, accounts: &mut Accounts) {
    let services = ACCOUNTS.map(|(service, _)| service);
    cards(ui, shared, accounts, &services);
    let mut confirmed = accounts.status.value.iter().flatten().filter(|account| account.confirmed);
    let has_playlists =
        |service: &str| ACCOUNTS.iter().any(|(it, card)| *it == service && card.has_playlists);
    if confirmed.any(|account| has_playlists(&account.service)) {
        let onward = ui.button("Sync your playlists").icon(IconName::Sync).primary();
        if onward.clicked() {
            ui.trigger(Command::Services);
        }
    }
    let secrets = shared.options.value.as_ref().map(|options| options.secrets.clone()).unwrap_or_default();
    if secrets.is_empty() {
        return;
    }
    let about = "Some services want one of these. Only you can read what is saved.";
    section(ui, "Keys and passwords", about, |ui| match secret_rows(ui, &secrets) {
        Some(SecretEvent::Set(secret)) => shared.ask_secret(ui, secret),
        Some(SecretEvent::Remove(secret)) => shared.remove_secret(ui, secret),
        Some(SecretEvent::Open(page)) => shared.open_url(ui, page),
        None => {}
    });
}

/// The logins to these services.
///
/// When it opens, the logins are asked for again, as one may have ended since. What is saved is read also
/// while a check is under way, which can take long and asks about the logins of before.
pub fn cards(ui: &mut Ui<'_>, shared: &mut Shared, accounts: &mut Accounts, services: &[&str]) {
    if ui.local_mut("opened", || true, std::mem::take) {
        accounts.status.reload();
    }
    if accounts.status.is_new() {
        shared.read_accounts(ui, &mut accounts.status);
    }
    loaded(ui, &accounts.status, |_, _| {});
    let checking = accounts.status.loading;
    for (service, card) in ACCOUNTS.into_iter().filter(|(service, _)| services.contains(service)) {
        let known = accounts.status.value.iter().flatten().find(|account| account.service == service);
        let login = accounts.logins.get_mut(service);
        match ui.key(service, |ui| card.show(ui, known, login, shared.editing, checking)) {
            Some(AccountEvent::LogIn) => {
                let login = accounts.logins.entry(service).or_default();
                *login = Login::default();
                shared.start_login(ui, service, &mut login.started);
            }
            Some(AccountEvent::LogOut) => shared.log_out(ui, service, card.name),
            Some(AccountEvent::Check) => accounts.status.reload(),
            Some(AccountEvent::OpenPage(url)) => shared.open_url(ui, url),
            Some(AccountEvent::Finish(code)) => shared.finish_login(ui, service, card.name, &code),
            Some(AccountEvent::Cancel) => drop(accounts.logins.remove(service)),
            None => {}
        }
    }
}
