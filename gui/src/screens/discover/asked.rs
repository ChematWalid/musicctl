//! What can be asked of a suggested song, and how it is done.

use cpui::Ui;

use crate::args;
use crate::components::suggestion_row::SuggestionEvent;
use crate::screens::stats::on_stats;
use crate::state::asked::Wish;
use crate::state::picked::copy;
use crate::state::shared::Shared;
use crate::state::suggestions::{Suggestion, Suggestions};

/// Does what was asked of `song`, wherever it is shown.
pub fn on_suggestion(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    suggestions: &mut Suggestions,
    song: Suggestion,
    event: SuggestionEvent,
) {
    match event {
        SuggestionEvent::Preview => suggestions.preview(ui, shared, &song.url),
        SuggestionEvent::Cancel => suggestions.cancel(ui, shared),
        SuggestionEvent::Stop => shared.control(ui, args!["stop"]),
        SuggestionEvent::Play => Suggestions::play(ui, shared, &song),
        SuggestionEvent::Add(target) => suggestions.add_to(ui, shared, vec![song.url], target),
        SuggestionEvent::Dismiss => suggestions.dismiss(ui, shared, &song),
        SuggestionEvent::MoreLikeThis => {
            shared.later(ui, move |model, _| model.wish = Some(Wish::Like(song.label())));
        }
        SuggestionEvent::OpenPage => shared.open_url(ui, song.url),
        SuggestionEvent::Library(event) => on_stats(ui, shared, event),
        SuggestionEvent::CopyLink => copy(ui, &song.url, "Copied the link"),
    }
}
