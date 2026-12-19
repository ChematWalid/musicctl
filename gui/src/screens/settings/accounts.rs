//! Logins to online services.

use std::collections::HashMap;

use cpui::Ui;

use crate::components::account_card::{AccountCard, AccountEvent, Login};
use crate::components::loaded::loaded;
use crate::state::accounts::Account;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;

/// As musicctl calls them, with how to log in. musicctl's own instructions end with a command for
/// the terminal.
const ACCOUNTS: [(&str, AccountCard<'static>); 3] = [
    (
        "spotify",
        AccountCard {
            name: "Spotify",
            about: "For your Liked Songs and private playlists.",
            steps: "Open the page and allow access. The browser then shows an error page, which is \
                    expected: copy its whole address and give it here.",
            needs_code: true,
        },
    ),
    (
        "ytmusic",
        AccountCard {
            name: "YouTube Music",
            about: "To push playlists, and to sync your own ones.",
            steps: "Open https://music.youtube.com in a browser where you are logged in. Open the \
                    developer tools (F12), tab Network, click a POST request named “browse” and copy its \
                    request headers. Then use the clipboard here.",
            needs_code: true,
        },
    ),
    (
        "lastfm",
        AccountCard {
            name: "Last.fm",
            about: "To send what you play.",
            steps: "Open the page, allow access, then come back and finish.",
            needs_code: false,
        },
    ),
];

#[derive(Default)]
pub struct Accounts {
    pub status: Loaded<Vec<Account>>,
    /// The logins that have started, by service.
    pub logins: HashMap<&'static str, Login>,
}

impl Accounts {
    /// Someone logged in or out. What was known about those services no longer holds, and if it is
    /// `done`, neither does a login that was started here.
    pub fn changed(&mut self, concerned: impl Fn(&str) -> bool, done: bool) {
        if done {
            self.logins.retain(|service, _| !concerned(service));
        }
        if let Some(known) = &mut self.status.value {
            known.retain(|account| !concerned(&account.service));
        }
        self.status.reload();
    }

    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        // A login may have ended since this was shown last.
        if ui.local_mut("opened", || true, std::mem::take) {
            self.status.reload();
        }
        // Also while a check is under way: that can take long and asks about the logins of before.
        if self.status.is_new() {
            shared.read_accounts(ui, &mut self.status, |g| &mut g.settings.accounts.status);
        }
        loaded(ui, &self.status, |_, _| {});
        for (service, card) in ACCOUNTS {
            let known = self.status.value.iter().flatten().find(|account| account.service == service);
            let login = self.logins.get_mut(service);
            match ui.key(service, |ui| card.show(ui, known, login, shared.editing)) {
                Some(AccountEvent::LogIn) => {
                    let login = self.logins.entry(service).or_default();
                    *login = Login::default();
                    shared.start_login(ui, service, &mut login.started);
                }
                Some(AccountEvent::LogOut) => shared.log_out(ui, service, card.name),
                Some(AccountEvent::OpenPage(url)) => shared.open_url(ui, url),
                Some(AccountEvent::Finish(code)) => shared.finish_login(ui, service, card.name, &code),
                Some(AccountEvent::Cancel) => drop(self.logins.remove(service)),
                None => {}
            }
        }
        let about = "ListenBrainz, Subsonic and Jellyfin use a token or password. For safety it never passes \
                     through this window: put it in secrets.toml next to the config file.";
        ui.text(about).muted().w_fill();
    }
}
