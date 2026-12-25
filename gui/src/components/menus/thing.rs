//! The menus of what is neither a song nor a playlist of the library.

use cpui::IconName;

use super::Menu;
use super::targets::target_menu;
use crate::components::activity::ItemEvent;
use crate::components::smart_rule_card::RuleEvent;
use crate::components::stats::StatsEvent;
use crate::components::suggestion_row::SuggestionEvent;
use crate::state::activity::{Group, RunState};
use crate::state::library::{Playlist, Source};
use crate::state::smart::Rule;
use crate::state::suggestions::Progress;

/// The menu of a song that is not in the library, with how it is with it. `artist` is its artist if the
/// library knows them.
pub fn suggestion_menu(
    progress: &Progress,
    playlists: &[Playlist],
    artist: Option<&str>,
) -> Menu<SuggestionEvent> {
    let mut menu = Menu::default();
    let (text, icon, event) = match progress {
        Progress::Loading { .. } => ("Cancel the preview", IconName::Close, SuggestionEvent::Cancel),
        Progress::Previewed { .. } => ("Stop the preview", IconName::Stop, SuggestionEvent::Stop),
        Progress::InLibrary => ("Play", IconName::Play, SuggestionEvent::Play),
        _ => ("Play a preview", IconName::Play, SuggestionEvent::Preview),
    };
    menu.item(text, event).icon(icon).when(!matches!(progress, Progress::Loading { can_cancel: false }));
    let free = !matches!(progress, Progress::Downloading(_));
    let targets = target_menu(playlists).map(&SuggestionEvent::Add);
    let (add, icon) = match progress {
        Progress::InLibrary => ("Add to", IconName::Plus),
        _ => ("Download and add to", IconName::Download),
    };
    menu.more(add, targets).icon(icon).when(free);
    menu.line();
    if let Some(artist) = artist {
        let page = StatsEvent::Open(Source::Artist(artist.to_owned()));
        menu.item("Go to artist", SuggestionEvent::Library(page));
    }
    menu.item("More like this", SuggestionEvent::MoreLikeThis).icon(IconName::Sparkle);
    menu.item("Not interested", SuggestionEvent::Dismiss).icon(IconName::Close).when(free);
    menu.line();
    menu.item("Open in YouTube Music", SuggestionEvent::OpenPage).icon(IconName::ExternalLink);
    menu.item("Copy link", SuggestionEvent::CopyLink).icon(IconName::Copy);
    menu
}

/// The menu of a rule whose playlist is not there; while `busy` it is being filled. With a playlist the rule
/// has the menu of that.
pub fn rule_menu(rule: &Rule, busy: bool) -> Menu<RuleEvent> {
    let mut menu = Menu::default();
    let open = if rule.tracks.is_some() { "Open" } else { "Build and open" };
    menu.item(open, RuleEvent::Open).icon(IconName::Music).when(!busy);
    menu.item("Update now", RuleEvent::Rebuild).icon(IconName::Refresh).when(!busy);
    menu.item("Edit rule…", RuleEvent::Edit).icon(IconName::Edit);
    menu.line();
    menu.item("Delete rule…", RuleEvent::Delete).icon(IconName::Trash).danger().when(!busy);
    menu
}

/// The menu of something that ran or runs.
pub fn run_menu(group: &Group<'_>) -> Menu<ItemEvent> {
    let mut menu = Menu::default();
    let run = &group.run;
    menu.item("Show details", ItemEvent::Details).icon(IconName::Info);
    let again = run.entry.is_some_and(|entry| entry.again().is_some());
    menu.item("Run again", ItemEvent::Again).icon(IconName::Refresh).when(again);
    let command = run.entry.map(|entry| entry.command.clone()).filter(|command| !command.is_empty());
    let known = command.is_some();
    let command = format!("musicctl {}", command.unwrap_or_default());
    menu.item("Copy command", ItemEvent::Copy(command)).icon(IconName::Copy).when(known);
    let message = run.error().map(str::to_owned).or(run.entry.and_then(|entry| entry.summary.clone()));
    let said = message.is_some();
    menu.item("Copy message", ItemEvent::Copy(message.unwrap_or_default())).when(said);
    if run.state() == RunState::Running {
        menu.line();
        let own = run.job.is_some_and(|job| job.can_cancel());
        menu.item("Cancel", ItemEvent::Cancel).icon(IconName::Close).danger().when(own);
    }
    menu
}

/// What can be done with a line of lyrics.
#[derive(Clone, Debug, PartialEq)]
pub enum LineAction {
    /// Play from there.
    Seek(f64),
    Copy(String),
}

/// The menu of the line that is `text` and begins at `start`, of all these `lyrics`; `None` where it has no
/// time, or the player cannot go there.
pub fn line_menu(text: &str, start: Option<f64>, lyrics: &str) -> Menu<LineAction> {
    let mut menu = Menu::default();
    let seek = LineAction::Seek(start.unwrap_or_default());
    menu.item("Play from here", seek).icon(IconName::Play).when(start.is_some());
    menu.item("Copy line", LineAction::Copy(text.to_owned())).icon(IconName::Copy).when(!text.is_empty());
    menu.item("Copy all lyrics", LineAction::Copy(lyrics.to_owned()));
    menu
}
