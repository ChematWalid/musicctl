//! A song that musicctl suggests: listen to it, download it, or do not see it again.

use cpui::{Font, IconName, TableColumn, TableRow, Ui};

use super::cover::cover;
use super::cut_text::cut_text;
use super::menus::menu_button;
use super::menus::targets::target_menu;
use super::own_keys::pass_press;
use super::song_names::song_names;
use crate::state::covers::Art;
use crate::state::library::Playlist;
use crate::state::playlists::Target;
use crate::state::suggestions::{Progress, Suggestion};
use crate::text::clock;
use crate::theme::{size, space};

/// What the user asked of a suggestion.
pub enum SuggestionEvent {
    /// Stream it.
    Preview,
    /// Give up the preview that is loading.
    Cancel,
    /// Stop the preview that plays.
    Stop,
    /// Play it from the library.
    Play,
    /// Download it.
    Add(Target),
    /// Not interested.
    Dismiss,
    MoreLikeThis,
    /// Its page on YouTube Music.
    OpenPage,
    CopyLink,
}

/// Its picture, and that of the song it was found with.
pub struct SuggestionArt {
    pub song: Art,
    pub seed: Art,
}

/// For a table of [`suggestion_row`]s.
pub fn suggestion_columns() -> [TableColumn<'static>; 5] {
    [
        TableColumn::new("Listen").w(size::COLUMN_BUTTON),
        TableColumn::new("Title").w_fill(),
        TableColumn::new("Because of").w_fill(),
        TableColumn::new("Length").w(size::COLUMN_LENGTH),
        TableColumn::new("Actions").w(size::COLUMN_SUGGESTION),
    ]
}

/// The cells of `song`; `art` finds its pictures.
pub fn suggestion_row(
    row: &mut TableRow<'_, '_>,
    song: &Suggestion,
    progress: &Progress,
    art: impl FnOnce(&Ui<'_>) -> SuggestionArt,
    playlists: &[Playlist],
) -> Option<SuggestionEvent> {
    let label = song.label();
    let (art, listened) = row.cell(|ui| (art(ui), listen(ui, &label, progress)));
    row.cell(|ui| song_names(ui, &art.song, song.cover_name(), &song.title, &song.artist));
    row.cell(|ui| state(ui, song, progress, &art.seed));
    row.cell(|ui| {
        if let Some(seconds) = song.duration {
            ui.text(clock(seconds)).muted().tabular_nums(true);
        }
    });
    row.cell(|ui| actions(ui, &label, progress, playlists)).or(listened)
}

/// The one button for what can be heard now.
fn listen(ui: &mut Ui<'_>, label: &str, progress: &Progress) -> Option<SuggestionEvent> {
    let (icon, name, tip, event) = match progress {
        Progress::Loading { .. } => (IconName::Close, "Cancel", "Cancel", SuggestionEvent::Cancel),
        Progress::Previewed { .. } => (IconName::Stop, "Stop", "Stop the preview", SuggestionEvent::Stop),
        Progress::InLibrary => (IconName::Play, "Play", "Play", SuggestionEvent::Play),
        Progress::New | Progress::Downloading(_) => {
            (IconName::Play, "Preview", "Listen without downloading", SuggestionEvent::Preview)
        }
        Progress::Blocked(_) => (IconName::Play, "Try again", "Try again", SuggestionEvent::Preview),
    };
    let ready = !matches!(progress, Progress::Loading { can_cancel: false });
    // The same button in all states, so that it keeps the focus.
    ui.key("listen", |ui| button(ui, icon, format_args!("{name}: {label}"), tip, ready)).then_some(event)
}

/// What happens with the song now, else why it is here.
fn state(ui: &mut Ui<'_>, song: &Suggestion, progress: &Progress, seed: &Art) {
    let (busy, text) = match progress {
        Progress::New if song.seed.is_empty() => return,
        Progress::New => return because_of(ui, seed, &song.seed),
        Progress::Loading { .. } => (true, "Loading…".to_owned()),
        Progress::Previewed { playing: true } => (false, "Preview plays".to_owned()),
        Progress::Previewed { playing: false } => (false, "Preview is paused".to_owned()),
        Progress::Downloading(None) => (true, "Downloading…".to_owned()),
        Progress::Downloading(Some(done)) => (true, format!("Downloading… {:.0} %", done * 100.0)),
        Progress::InLibrary => (false, "In your library".to_owned()),
        Progress::Blocked(why) => (false, why.clone()),
    };
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        if busy {
            ui.spinner();
        }
        cell_text(ui, &text);
    });
}

/// The song that a suggestion comes from.
fn because_of(ui: &mut Ui<'_>, art: &Art, song: &str) {
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        cover(ui, art, song, size::COVER_SMALL);
        cell_text(ui, song);
    });
}

fn cell_text(ui: &mut Ui<'_>, text: &str) {
    let font = Font::ui(ui.theme().font_size);
    ui.column().w_fill().items_start().children(|ui| cut_text(ui, text, font, |text| text.muted()));
}

fn actions(
    ui: &mut Ui<'_>,
    label: &str,
    progress: &Progress,
    playlists: &[Playlist],
) -> Option<SuggestionEvent> {
    let mut event = None;
    ui.row().children(|ui| {
        let free = !matches!(progress, Progress::Downloading(_));
        let add = ui.button(format_args!("Add to a playlist: {label}")).icon(IconName::Plus).icon_only();
        let add = add.large().ghost().disabled(!free).focusable_when_disabled(true);
        let add = add.tooltip("Download and add to…").response();
        event = menu_button(ui, &add, || target_menu(playlists)).event.map(SuggestionEvent::Add);
        if button(ui, IconName::Sparkle, format_args!("More like this: {label}"), "More like this", true) {
            event = Some(SuggestionEvent::MoreLikeThis);
        }
        if button(ui, IconName::Close, format_args!("Not interested: {label}"), "Not interested", free) {
            event = Some(SuggestionEvent::Dismiss);
        }
    });
    event
}

fn button(ui: &mut Ui<'_>, icon: IconName, name: std::fmt::Arguments<'_>, tip: &str, enabled: bool) -> bool {
    let button = ui.button(name).icon(icon).icon_only().large().ghost().disabled(!enabled);
    let button = button.focusable_when_disabled(true).tooltip(tip).response();
    pass_press(ui, &button);
    button.clicked()
}
