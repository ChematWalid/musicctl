//! Which fonts the next start has, and how they look before that.

mod sample;

use std::sync::Arc;
use std::sync::mpsc::channel;
use std::time::Duration;

use cpui::Ui;

pub use self::sample::Samples;
use super::client::Client;
use super::envelope::Envelope;
use super::message::message;
use super::model::Model;
use super::themes::Listing;
use crate::args;
use crate::fonts::Fonts;
use crate::nav::Command;
use crate::text::{RESTART, RESTARTS};

/// The start waits as long as this for musicctl, and goes on with the fonts that it knows.
const PATIENCE: Duration = Duration::from_secs(5);

/// The fonts that the settings say now. `known` is what they said when the GUI was last open: only if they were
/// changed since then is musicctl asked, as that takes a moment.
pub fn at_start(client: &Arc<dyn Client>, known: &Fonts, other_settings: bool) -> Fonts {
    if known.is_current() && !other_settings {
        return known.clone();
    }
    asked(client, PATIENCE).unwrap_or_else(|| known.clone())
}

/// What musicctl answers within `patience`.
pub fn asked(client: &Arc<dyn Client>, patience: Duration) -> Option<Fonts> {
    let (tell, answer) = channel();
    let client = client.clone();
    std::thread::spawn(move || {
        let said = client.command(&args!["theme", "list"]).ok().and_then(read);
        let _ = tell.send(said);
    });
    answer.recv_timeout(patience).ok().flatten()
}

fn read(envelope: Envelope) -> Option<Fonts> {
    let data = envelope.data_or_problem::<Listing>().ok()?;
    Some(data.fonts)
}

impl Model {
    /// Whether the fonts that are chosen need another start.
    pub fn font_waits(&self) -> bool {
        self.shared.opened.fonts.waits_for(&self.window.state.fonts)
    }

    /// Says on every page that the usual fonts come with the next start, for who cannot read the present ones.
    pub(super) fn tell_usual_fonts(&self, ui: &mut Ui<'_>) {
        if self.shared.opened.fonts.waits_for(&Fonts::default()) {
            let text = message(ui, "The usual font comes with the next start of the GUI");
            text.description(RESTARTS).action(RESTART, Command::Restart).key("font");
        }
    }
}
