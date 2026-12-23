//! The page of a search that found nothing: what to do next.

use cpui::{IconName, Ui};

use super::empty::empty_with;
use crate::theme::space;

pub enum NextStep {
    /// Not only in this playlist.
    Everywhere,
    /// Look for a song to download.
    Download,
    ClearFilter,
}

/// `playlist` is the only place that was looked in, if it is one.
pub fn nothing_found(
    ui: &mut Ui<'_>,
    words: &str,
    playlist: Option<&str>,
    filtered: bool,
) -> Option<NextStep> {
    let mut step = None;
    let title = match playlist {
        Some(playlist) => format!("No results for “{words}” in {playlist}"),
        None => format!("No results for “{words}”"),
    };
    let about = "Fewer or other words may find it, or the song is not in your library yet.";
    empty_with(ui, IconName::Search, &title, about, |ui| {
        ui.flow().w_fill().gap(space::SMALL).justify_center().children(|ui| {
            if playlist.is_some() && ui.button("Search everywhere").primary().clicked() {
                step = Some(NextStep::Everywhere);
            }
            if filtered && ui.button("Clear the filter").outline().clicked() {
                step = Some(NextStep::ClearFilter);
            }
            let download = ui.button("Search on YouTube Music").icon(IconName::Download);
            let download = if playlist.is_some() { download.outline() } else { download.primary() };
            if download.clicked() {
                step = Some(NextStep::Download);
            }
        });
    });
    step
}
