//! Logins: their start, the page to allow access on, and their end.

use cpui::Ui;
use serde_json::Value;

use super::loaded::Loaded;
use super::shared::Shared;
use crate::args;

impl Shared {
    /// Starts a login; `slot` (see [`Shared::read`]) gets the page to open.
    pub fn start_login(
        &self,
        ui: &Ui<'_>,
        service: &str,
        slot: &mut Loaded<Value>,
        find: fn(&mut crate::app::Gui) -> &mut Loaded<Value>,
    ) {
        self.read(ui, slot, find, args!["auth", service, "--start"]);
    }

    /// Ends the login to `service`, called `name`, with what the user copied; may be empty.
    pub fn finish_login(&mut self, ui: &Ui<'_>, service: &str, name: &str, code: &str) {
        let code = code.trim();
        let last = if code.is_empty() { "--finish".into() } else { format!("--finish={code}") };
        let args = args!["auth", service, last];
        self.act_then(ui, args, format!("Logged in to {name}"), |gui, _| gui.settings.logged_in());
    }

    /// Opens a web page in the browser.
    pub fn open_url(&self, ui: &Ui<'_>, url: String) {
        if !url.starts_with("https://") && !url.starts_with("http://") {
            return;
        }
        self.call(
            ui,
            move |_| std::process::Command::new("xdg-open").arg(url).status(),
            |gui, _, status| {
                if !status.is_ok_and(|status| status.success()) {
                    gui.shared.error = Some("Cannot open the browser: copy the address instead.".into());
                }
            },
        );
    }
}
