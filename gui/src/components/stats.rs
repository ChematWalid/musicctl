//! What the statistics say: a sentence, ranked songs, artists and groups, and the records.

use cpui::{FontWeight, Rect, Response, Sizing, Theme, Ui};

use super::album_card::AlbumCard;
use super::cover::cover;
use super::link_text::{Look, Words, album_words, artist_words, link_paragraph, link_text};
use super::menus::known::{Known, Thing};
use super::menus::{Spot, menu_on};
use super::play_cover::play_cover;
use super::shelf::Shelf;
use super::song_card::SongCardEvent;
use super::song_names::title_and_artists;
use crate::state::asked::SongAction;
use crate::state::covers::Art;
use crate::state::library::Source;
use crate::state::listening::Record;
use crate::state::picked::{Named, Picked};
use crate::text::count_plays;
use crate::theme::{DISPLAY, size, space, text};

/// What was asked of a name or cover in the statistics, or on the page of an artist.
#[derive(Clone, Debug, PartialEq)]
pub enum StatsEvent {
    /// The page of an artist or album.
    Open(Source),
    /// The songs of the library that pass this filter.
    Filter(String),
    /// This file.
    Play(String),
    /// All of this.
    PlayAll(Source),
    /// Something else asked of these songs.
    Songs(Picked, SongAction),
}

/// The menu of `thing` on `row`, whose play button has the keyboard.
pub fn thing_menu(
    ui: &mut Ui<'_>,
    (row, keys): (&Response, &Response),
    thing: &Thing,
    known: Known<'_>,
) -> Option<StatsEvent> {
    let menu = menu_on(ui, Spot::with_keys(row, keys), || thing.menu(known));
    menu.event.map(|action| StatsEvent::Songs(thing.picked(), action))
}

/// The one thing to know, as a sentence, and what adds to it, maybe with links.
pub fn finding(
    ui: &mut Ui<'_>,
    art: Option<(&Art, &str)>,
    sentence: &str,
    more: &[Words],
) -> Option<StatsEvent> {
    let low = ui.window_size().1 < size::ROOMY_FROM;
    ui.row().w_fill().gap(space::PAGE).items_center().children(|ui| {
        if let Some((art, of)) = art {
            cover(ui, art, of, size::COVER_SHELF);
        }
        ui.column().w_fill().max_w(size::FORM).gap(space::SMALL).children(|ui| {
            let size = if low { text::DISPLAY_SMALL } else { text::FINDING };
            let line = ui.text(sentence).font(DISPLAY).font_bold().text_size(size).line_height(size * 1.15);
            line.letter_spacing(-0.2).w_fill().selectable();
            link_paragraph(ui, more).map(StatsEvent::Open)
        })
    })
}

/// One line of a ranking.
#[derive(Default)]
pub struct Rank {
    /// Its cover; `None` for things without one, such as a genre.
    pub art: Option<Art>,
    pub name: String,
    /// What a click on the name does; `None` for what is only told.
    pub open: Option<StatsEvent>,
    /// What the button on the cover plays.
    pub play: Option<StatsEvent>,
    /// What its menu is about; `None` for what is only told.
    pub thing: Option<Thing>,
    /// More about it, maybe with links.
    pub about: Vec<Words>,
    /// What it is ranked by, and how that is written.
    pub amount: f64,
    pub shown: String,
}

/// `ranks` below `title`, each with a bar as long as its part of `whole`, or else of the largest.
pub fn ranking(
    ui: &mut Ui<'_>,
    title: &str,
    ranks: &[Rank],
    whole: Option<f64>,
    known: Known<'_>,
) -> Option<StatsEvent> {
    let mut event = None;
    ui.column().w_fill().gap(space::SMALL).children(|ui| {
        ui.heading(title);
        if ranks.is_empty() {
            ui.text("Nothing here yet.").muted();
            return;
        }
        let largest = ranks.iter().map(|rank| rank.amount).fold(f64::MIN_POSITIVE, f64::max);
        for (i, rank) in ranks.iter().enumerate() {
            ui.key(i, |ui| {
                let share = (rank.amount / whole.unwrap_or(largest)) as f32;
                event = row(ui, rank, (share, rank.amount == largest), known).or(event.take());
            });
        }
    });
    event
}

/// Only the `first` has the accent: it is what the ranking says.
fn row(ui: &mut Ui<'_>, rank: &Rank, (share, first): (f32, bool), known: Known<'_>) -> Option<StatsEvent> {
    let (mut event, mut keys) = (None, None);
    let row = ui.row().w_fill().gap(space::MEDIUM).items_center();
    let ((), row) = row.children_with_response(|ui| {
        if let Some(art) = &rank.art {
            match &rank.play {
                Some(play) => {
                    let button = play_cover(ui, art, &rank.name, size::COVER_ROW, &rank.name, true);
                    event = button.clicked().then(|| play.clone());
                    keys = Some(button);
                }
                None => cover(ui, art, &rank.name, size::COVER_ROW),
            }
        }
        ui.column().w_fill().gap(space::TIGHT).children(|ui| {
            ui.row().w_fill().gap(space::SMALL).items_baseline().children(|ui| {
                event = names(ui, rank).or(event.take());
                ui.text(&rank.shown).muted().text_sm().tabular_nums(true);
            });
            ui.canvas(Sizing::FILL, size::BAR).pointer_events_none().paint(|p| {
                let (w, h) = p.size();
                let t = *p.theme();
                p.rounded(Rect::new(0.0, 0.0, w, h), h / 2.0, t.muted);
                p.rounded(
                    Rect::new(0.0, 0.0, (w * share).max(h), h),
                    h / 2.0,
                    if first { t.accent } else { t.border_strong },
                );
            });
        });
    });
    let Some(thing) = &rank.thing else { return event };
    thing_menu(ui, (&row, keys.as_ref().unwrap_or(&row)), thing, known).or(event)
}

/// The name and what is told about it.
fn names(ui: &mut Ui<'_>, rank: &Rank) -> Option<StatsEvent> {
    let mut event = None;
    match &rank.open {
        Some(open) => {
            let plain = Theme { accent: ui.theme().foreground, ..ui.theme() };
            let clicked = ui.with_theme(plain, |ui| {
                let name = ui.rich_text(|line| {
                    line.link(&rank.name, ()).font_weight(FontWeight::MEDIUM);
                });
                name.truncate().clicked_key().is_some()
            });
            event = clicked.then(|| open.clone());
        }
        None => drop(ui.text(&rank.name).font_medium().truncate()),
    }
    let small = Look::small(ui);
    ui.column().w_fill().children(|ui| {
        if let (Some(source), _) = link_text(ui, &rank.about, small) {
            event = Some(StatsEvent::Open(source));
        }
    });
    event
}

/// Records beside each other, each with its cover as `art` gives it. For something in
/// [`shelves`](super::shelf::shelves).
pub fn records_shelf(
    ui: &mut Ui<'_>,
    title: &str,
    width: f32,
    (records, known): (&[Record], Known<'_>),
    mut art: impl FnMut(&Ui<'_>, &str) -> Art,
) -> Option<StatsEvent> {
    let mut event = None;
    ui.column().w_fill().gap(space::SMALL).children(|ui| {
        ui.heading(title);
        let room = width - 2.0 * space::PAGE;
        let count = ((room + space::LARGE) / (size::COVER_SHELF + space::LARGE)) as usize;
        ui.row().w_fill().gap(space::LARGE).items_start().children(|ui| {
            for record in records.iter().take(count.max(1)) {
                ui.key(&record.file, |ui| {
                    let art = art(ui, &record.file);
                    event = shelved(ui, record, &art, known).or(event.take());
                });
            }
        });
    });
    event
}

fn shelved(ui: &mut Ui<'_>, record: &Record, art: &Art, known: Known<'_>) -> Option<StatsEvent> {
    let card = ui.column().w(size::COVER_SHELF).gap(space::HAIR).items_start();
    let ((event, play), card) = card.children_with_response(|ui| {
        let play = play_cover(ui, art, &record.file, size::COVER_SHELF, &record.album, true);
        ui.column().h(space::TIGHT).children(|_| {});
        let name = Look { color: ui.theme().foreground, weight: FontWeight::MEDIUM, ..Look::quiet(ui) };
        let (album, _) = link_text(ui, &album_words(&record.album, &record.artist), name);
        let small = Look::small(ui);
        let (artist, _) = ui.key("artist", |ui| link_text(ui, &artist_words(&record.artist, &[]), small));
        ui.text(count_plays(record.plays)).muted().text_sm().tabular_nums(true);
        (album.or(artist).map(StatsEvent::Open), play)
    });
    let thing = Thing::album(&record.album, &record.artist);
    let played = play.clicked().then(|| StatsEvent::PlayAll(thing.picked().source));
    thing_menu(ui, (&card, &play), &thing, known).or(played).or(event)
}

/// A play, and when it was.
pub struct Played {
    pub art: Art,
    pub title: String,
    pub artist: String,
    /// `None` for a song that is not in the library: it cannot be played.
    pub file: Option<String>,
    pub when: String,
}

/// The newest plays; `play` gives one of them by its place, for those on screen only. Returns the area too,
/// for its scroll position.
pub fn play_history(
    ui: &mut Ui<'_>,
    count: usize,
    known: Known<'_>,
    mut play: impl FnMut(&Ui<'_>, usize) -> Played,
) -> (Option<StatsEvent>, Response) {
    let mut event = None;
    let area = ui.list(count).row_height(size::TRACK_ROW).fill().show(|ui, i| {
        let Played { art, title, artist, file, when } = play(ui, i);
        let of = format!("{artist} - {title}");
        let mut keys = None;
        let row = ui.row().fill().pr(space::LARGE).gap(space::MEDIUM).items_center();
        let ((), row) = row.children_with_response(|ui| {
            match &file {
                Some(file) => {
                    let button = play_cover(ui, &art, &of, size::COVER_ROW, &title, true);
                    event = button.clicked().then(|| StatsEvent::Play(file.clone())).or(event.take());
                    keys = Some(button);
                }
                None => cover(ui, &art, &of, size::COVER_ROW),
            }
            let (artists, small) = (artist_words(&artist, &[]), Look::small(ui));
            if let (Some(source), _) = title_and_artists(ui, &title, &artists, small, false) {
                event = Some(StatsEvent::Open(source));
            }
            ui.text(when).muted().text_sm().tabular_nums(true);
        });
        if let (Some(file), Some(keys)) = (file, keys) {
            let thing = Thing::Song { song: Named { file, label: of, title }, artist };
            event = thing_menu(ui, (&row, &keys), &thing, known).or(event.take());
        }
    });
    (event, area)
}
