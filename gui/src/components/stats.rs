//! What the statistics say: a sentence, ranked songs, artists and groups, and the records.

use cpui::{Font, FontWeight, Rect, Sizing, Ui};

use super::cover::cover;
use super::cut_text::cut_text;
use super::song_names::song_names;
use crate::state::covers::Art;
use crate::state::listening::Record;
use crate::theme::{DISPLAY, size, space, text};

/// The one thing to know, as a sentence, and what adds to it.
pub fn finding(ui: &mut Ui<'_>, art: Option<(&Art, &str)>, sentence: &str, more: &str) {
    let low = ui.window_size().1 < size::ROOMY_FROM;
    ui.row().w_fill().gap(space::PAGE).items_center().children(|ui| {
        if let Some((art, of)) = art {
            cover(ui, art, of, size::COVER_SHELF);
        }
        ui.column().w_fill().max_w(size::FORM).gap(space::SMALL).children(|ui| {
            let size = if low { text::DISPLAY_SMALL } else { text::FINDING };
            let line = ui.text(sentence).font(DISPLAY).font_bold().text_size(size).line_height(size * 1.15);
            line.letter_spacing(-0.2).w_fill().selectable();
            if !more.is_empty() {
                ui.text(more).muted().w_fill().selectable();
            }
        });
    });
}

/// One line of a ranking.
pub struct Rank {
    /// Its cover; `None` for things without one, such as a genre.
    pub art: Option<Art>,
    pub name: String,
    /// Empty when there is nothing to add.
    pub about: String,
    /// What it is ranked by, and how that is written.
    pub amount: f64,
    pub shown: String,
}

/// `ranks` below `title`, each with a bar as long as its part of `whole`, or else of the largest.
pub fn ranking(ui: &mut Ui<'_>, title: &str, ranks: &[Rank], whole: Option<f64>) {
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
                row(ui, rank, share, rank.amount == largest);
            });
        }
    });
}

/// Only the `first` has the accent: it is what the ranking says.
fn row(ui: &mut Ui<'_>, rank: &Rank, share: f32, first: bool) {
    ui.row().w_fill().gap(space::MEDIUM).items_center().children(|ui| {
        if let Some(art) = &rank.art {
            cover(ui, art, &rank.name, size::COVER_ROW);
        }
        ui.column().w_fill().gap(space::TIGHT).children(|ui| {
            ui.row().w_fill().gap(space::SMALL).items_baseline().children(|ui| {
                ui.text(&rank.name).font_medium().truncate();
                ui.text(&rank.about).muted().text_sm().truncate().w_fill();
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
}

/// Records side by side, as many as fit into a page `width` wide, each with its cover as `art` gives it.
pub fn shelf(
    ui: &mut Ui<'_>,
    title: &str,
    width: f32,
    records: &[Record],
    mut art: impl FnMut(&Ui<'_>, &str) -> Art,
) {
    ui.column().w_fill().gap(space::SMALL).children(|ui| {
        ui.heading(title);
        let room = width - 2.0 * space::PAGE;
        let count = ((room + space::LARGE) / (size::COVER_SHELF + space::LARGE)) as usize;
        ui.row().w_fill().gap(space::LARGE).items_start().children(|ui| {
            for record in records.iter().take(count.max(1)) {
                ui.key(&record.file, |ui| {
                    ui.column().w(size::COVER_SHELF).gap(space::HAIR).items_start().children(|ui| {
                        let art = art(ui, &record.file);
                        cover(ui, &art, &record.file, size::COVER_SHELF);
                        ui.column().h(space::TIGHT).children(|_| {});
                        let t = ui.theme();
                        cut_text(
                            ui,
                            &record.album,
                            Font::ui(t.font_size).weight(FontWeight::MEDIUM),
                            |text| text.font_medium(),
                        );
                        cut_text(ui, &record.artist, Font::ui(t.font_size_sm), |text| text.muted().text_sm());
                        ui.text(crate::text::count_plays(record.plays)).muted().text_sm().tabular_nums(true);
                    });
                });
            }
        });
    });
}

/// A play, and when it was.
pub struct Played {
    pub art: Art,
    pub title: String,
    pub artist: String,
    pub when: String,
}

/// The newest plays; `play` gives one of them by its place, for those on screen only.
pub fn play_history(ui: &mut Ui<'_>, count: usize, mut play: impl FnMut(&Ui<'_>, usize) -> Played) {
    ui.list(count).row_height(size::TRACK_ROW).fill().show(|ui, i| {
        let Played { art, title, artist, when } = play(ui, i);
        ui.row().fill().pr(space::LARGE).gap(space::MEDIUM).items_center().children(|ui| {
            song_names(ui, &art, &format!("{artist} - {title}"), &title, &artist);
            ui.text(when).muted().text_sm().tabular_nums(true);
        });
    });
}
