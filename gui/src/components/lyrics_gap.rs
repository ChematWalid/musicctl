//! What is said where a song has no lyrics, or none with times, and what can be done about it.

use cpui::{IconName, Ui};

use crate::state::lyrics::{Step, WRITE};
use crate::theme::space;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum LyricsEvent {
    /// Look for them online.
    Fetch,
    /// Write them down by listening.
    Write,
}

/// `gap` says what is missing, before it was looked for.
pub fn lyrics_gap(ui: &mut Ui<'_>, gap: &str, step: Option<Step>) -> Option<LyricsEvent> {
    let fetch = Some(("Fetch lyrics", IconName::Download, LyricsEvent::Fetch));
    let (says, button) = match step {
        None => (gap, fetch),
        Some(Step::Looking) => ("Looking for lyrics…", None),
        Some(Step::Writing) => ("Writing them down. This takes a while…", None),
        Some(Step::NotFound { can_write: true }) => {
            ("No lyrics found.", Some((WRITE, IconName::Mic, LyricsEvent::Write)))
        }
        Some(Step::NotFound { can_write: false }) => ("No lyrics found.", None),
        Some(Step::Offline) => {
            ("No answer. Is there a network?", Some(("Try again", IconName::Refresh, LyricsEvent::Fetch)))
        }
    };
    ui.flow().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
        ui.text(says).muted().text_sm();
        let (name, icon, event) = button?;
        ui.button(name).icon(icon).outline().clicked().then_some(event)
    })
}
