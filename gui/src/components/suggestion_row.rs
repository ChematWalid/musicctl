//! A song that musicctl suggests: listen to it, download it, or do not see it again.

use cpui::{Font, IconName, TableColumn, TableRow, Ui};

use super::cover::cover;
use super::cut_text::cut_text;
use super::link_text::{Look, Words, artist_words};
use super::menus::known::{Known, Thing};
use super::menus::menu_button;
use super::menus::targets::target_menu;
use super::own_keys::pass_press;
use super::play_cover::play_cover;
use super::song_names::title_and_artists;
use super::stats::{StatsEvent, thing_menu};
use crate::state::covers::Art;
use crate::state::library::Playlist;
use crate::state::picked::Named;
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
    /// The page of the artist, or something asked of the song that it was found with.
    Library(StatsEvent),
}

/// Its picture, and that of the song it was found with.
pub struct SuggestionArt {
    pub song: Art,
    pub seed: Art,
    /// The file of that one, if the library has it.
    pub seed_file: Option<String>,
    /// Whether the library has songs of the artist.
    pub known_artist: bool,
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
    known: Known<'_>,
) -> Option<SuggestionEvent> {
    let label = song.label();
    let (art, listened) = row.cell(|ui| (art(ui), listen(ui, &label, progress)));
    let named = row.cell(|ui| names(ui, song, progress, &art));
    let seed = row.cell(|ui| state(ui, song, progress, &art, known));
    row.cell(|ui| {
        if let Some(seconds) = song.duration {
            ui.text(clock(seconds)).muted().tabular_nums(true);
        }
    });
    row.cell(|ui| actions(ui, &label, progress, known.playlists)).or(listened).or(named).or(seed)
}

/// Its cover, which plays it as the button before it does, its title and its artist.
fn names(
    ui: &mut Ui<'_>,
    song: &Suggestion,
    progress: &Progress,
    art: &SuggestionArt,
) -> Option<SuggestionEvent> {
    let plays = match progress {
        Progress::New | Progress::Downloading(_) | Progress::Blocked(_) => Some(SuggestionEvent::Preview),
        Progress::InLibrary => Some(SuggestionEvent::Play),
        Progress::Loading { .. } | Progress::Previewed { .. } => None,
    };
    ui.row().fill().gap(space::MEDIUM).items_center().children(|ui| {
        let (of, side) = (song.cover_name(), size::COVER_ROW);
        let used = ui.key("cover", |ui| match plays {
            Some(event) => {
                play_cover(ui, &art.song, of, side, &song.label(), false).clicked().then_some(event)
            }
            None => {
                cover(ui, &art.song, of, side);
                None
            }
        });
        let words =
            if art.known_artist { artist_words(&song.artist, &[]) } else { vec![Words::plain(&song.artist)] };
        let look = Look::small(ui).in_row();
        let (opened, _) = title_and_artists(ui, &song.title, &words, look, false);
        opened.map(|source| SuggestionEvent::Library(StatsEvent::Open(source))).or(used)
    })
}

/// The one button for what can be heard now.
///
/// The button is the same in all states, so that it keeps the focus.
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
    ui.key("listen", |ui| button(ui, icon, format_args!("{name}: {label}"), tip, ready)).then_some(event)
}

/// What happens with the song now, else why it is here.
fn state(
    ui: &mut Ui<'_>,
    song: &Suggestion,
    progress: &Progress,
    art: &SuggestionArt,
    known: Known<'_>,
) -> Option<SuggestionEvent> {
    let (busy, text) = match progress {
        Progress::New if song.seed.is_empty() => return None,
        Progress::New => return because_of(ui, art, &song.seed, known).map(SuggestionEvent::Library),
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
    None
}

/// The song that a suggestion comes from. Its cover plays it, and has its menu, if the library has it.
fn because_of(ui: &mut Ui<'_>, art: &SuggestionArt, label: &str, known: Known<'_>) -> Option<StatsEvent> {
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        let event = match &art.seed_file {
            None => {
                cover(ui, &art.seed, label, size::COVER_SMALL);
                None
            }
            Some(file) => {
                let button = play_cover(ui, &art.seed, label, size::COVER_SMALL, label, true);
                let (artist, title) = label.split_once(" - ").unwrap_or(("", label));
                let song = Named { file: file.clone(), label: label.into(), title: title.into() };
                let thing = Thing::Song { song, artist: artist.into() };
                let asked = thing_menu(ui, (&button, &button), &thing, known);
                asked.or(button.clicked().then(|| StatsEvent::Play(file.clone())))
            }
        };
        cell_text(ui, label);
        event
    })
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
