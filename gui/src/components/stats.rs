//! What the statistics say: a sentence, ranked songs, artists and groups, and the records.

use cpui::{FontWeight, Rect, Response, Sizing, Theme, Ui};

use super::cover::cover;
use super::link_text::{Look, Words, album_words, artist_words, link_paragraph, link_text};
use super::play_cover::play_cover;
use super::song_names::title_and_artists;
use crate::state::covers::Art;
use crate::state::library::Source;
use crate::state::listening::Record;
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
    /// More about it, maybe with links.
    pub about: Vec<Words>,
    /// What it is ranked by, and how that is written.
    pub amount: f64,
    pub shown: String,
}

/// `ranks` below `title`, each with a bar as long as its part of `whole`, or else of the largest.
pub fn ranking(ui: &mut Ui<'_>, title: &str, ranks: &[Rank], whole: Option<f64>) -> Option<StatsEvent> {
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
                event = row(ui, rank, share, rank.amount == largest).or(event.take());
            });
        }
    });
    event
}

/// Only the `first` has the accent: it is what the ranking says.
fn row(ui: &mut Ui<'_>, rank: &Rank, share: f32, first: bool) -> Option<StatsEvent> {
    let mut event = None;
    ui.row().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
        if let Some(art) = &rank.art {
            match &rank.play {
                Some(play) if play_cover(ui, art, &rank.name, size::COVER_ROW, &rank.name, true) => {
                    event = Some(play.clone());
                }
                Some(_) => {}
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
    event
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

/// Records side by side, as many as fit into a page `width` wide, each with its cover as `art` gives it.
pub fn shelf(
    ui: &mut Ui<'_>,
    title: &str,
    width: f32,
    records: &[Record],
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
                    event = shelved(ui, record, &art).or(event.take());
                });
            }
        });
    });
    event
}

fn shelved(ui: &mut Ui<'_>, record: &Record, art: &Art) -> Option<StatsEvent> {
    ui.column().w(size::COVER_SHELF).gap(space::HAIR).items_start().children(|ui| {
        let play = play_cover(ui, art, &record.file, size::COVER_SHELF, &record.album, true);
        ui.column().h(space::TIGHT).children(|_| {});
        let name = Look { color: ui.theme().foreground, weight: FontWeight::MEDIUM, ..Look::quiet(ui) };
        let (album, _) = link_text(ui, &album_words(&record.album, &record.artist), name);
        let small = Look::small(ui);
        let (artist, _) = ui.key("artist", |ui| link_text(ui, &artist_words(&record.artist, &[]), small));
        ui.text(count_plays(record.plays)).muted().text_sm().tabular_nums(true);
        if play {
            let (artist, album) = (record.artist.clone(), record.album.clone());
            return Some(StatsEvent::PlayAll(Source::Album { artist, album }));
        }
        album.or(artist).map(StatsEvent::Open)
    })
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
    mut play: impl FnMut(&Ui<'_>, usize) -> Played,
) -> (Option<StatsEvent>, Response) {
    let mut event = None;
    let area = ui.list(count).row_height(size::TRACK_ROW).fill().show(|ui, i| {
        let Played { art, title, artist, file, when } = play(ui, i);
        ui.row().fill().pr(space::LARGE).gap(space::MEDIUM).items_center().children(|ui| {
            let of = format!("{artist} - {title}");
            match file {
                Some(file) if play_cover(ui, &art, &of, size::COVER_ROW, &title, true) => {
                    event = Some(StatsEvent::Play(file));
                }
                Some(_) => {}
                None => cover(ui, &art, &of, size::COVER_ROW),
            }
            let (artists, small) = (artist_words(&artist, &[]), Look::small(ui));
            if let (Some(source), _) = title_and_artists(ui, &title, &artists, small, false) {
                event = Some(StatsEvent::Open(source));
            }
            ui.text(when).muted().text_sm().tabular_nums(true);
        });
    });
    (event, area)
}
