//! Logins to online services.

use cpui::Ui;
use serde_json::Value;

use crate::components::account_card::{AccountCard, AccountEvent, Login};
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
    login: Loaded<Value>,
    /// Service of the login that was started.
    pub service: &'static str,
    /// What the user pasted to finish the login. Secret.
    code: String,
}

impl Accounts {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        for (service, card) in ACCOUNTS {
            let login = (self.service == service).then_some(Login {
                started: &self.login,
                code: &mut self.code,
                busy: shared.editing,
            });
            match ui.key(service, |ui| card.show(ui, login)) {
                Some(AccountEvent::LogIn) => {
                    (self.service, self.code) = (service, String::new());
                    shared.start_login(ui, service, &mut self.login, |g| &mut g.settings.accounts.login);
                }
                Some(AccountEvent::OpenPage(url)) => shared.open_url(ui, url),
                Some(AccountEvent::Finish(code)) => shared.finish_login(ui, service, card.name, &code),
                Some(AccountEvent::NothingCopied) => shared.error = Some("The clipboard is empty.".into()),
                None => {}
            }
        }
        let about = "ListenBrainz, Subsonic and Jellyfin use a token or password. For safety it never passes \
                     through this window: put it in secrets.toml next to the config file.";
        ui.text(about).muted().w_fill();
    }
}
