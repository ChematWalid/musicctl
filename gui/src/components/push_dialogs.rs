//! Before a push to YouTube Music, and what came of it.

use cpui::Ui;

use super::menus::known::{Known, Thing};
use super::more_button::{more_button, row_menu};
use super::own_keys::take_keys;
use super::preview_button::preview_button;
use super::stats::StatsEvent;
use crate::state::push::{AFTER, BEFORE, Pushed, Song};
use crate::text::count_tracks;
use crate::theme::{size, space};

/// What was chosen before a push.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BeforePush {
    /// Find out what it would change.
    Preview,
    Push,
}

/// Asks `question`; `preview` shows what was found out so far. It is open after `ui.open_dialog(BEFORE)`.
pub fn before_push(
    ui: &mut Ui<'_>,
    question: &str,
    looking: bool,
    preview: impl FnOnce(&mut Ui<'_>),
) -> Option<BeforePush> {
    let mut chosen = None;
    ui.dialog(BEFORE).title("Push to YouTube Music?").children(|ui| {
        take_keys();
        ui.text(question).w_fill();
        ui.scroll().w_fill().max_h(size::VERSIONS_MAX).children(preview);
        ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
            if preview_button(ui, "Push", looking) {
                chosen = Some(BeforePush::Preview);
            }
            ui.spacer();
            if ui.button("Cancel").outline().clicked() {
                ui.close_dialog(BEFORE);
            }
            if ui.button("Push").danger().clicked() {
                ui.close_dialog(BEFORE);
                chosen = Some(BeforePush::Push);
            }
        });
    });
    chosen
}

/// It is open after `ui.open_dialog(AFTER)`. `file` finds that of a song in the library: such a song has its menu.
pub fn after_push(
    ui: &mut Ui<'_>,
    results: &[Pushed],
    known: Known<'_>,
    mut file: impl FnMut(&str) -> Option<String>,
) -> Option<StatsEvent> {
    let mut asked = None;
    ui.dialog(AFTER).title("Pushed to YouTube Music").children(|ui| {
        take_keys();
        ui.scroll().w_fill().max_h(size::VERSIONS_MAX).gap(space::LARGE).children(|ui| {
            for result in results {
                asked = ui.key(&result.playlist, |ui| one(ui, result, known, &mut file)).or(asked.take());
            }
        });
        ui.row().w_fill().justify_end().children(|ui| {
            if ui.button("Close").outline().clicked() {
                ui.close_dialog(AFTER);
            }
        });
    });
    if asked.is_some() {
        ui.close_dialog(AFTER);
    }
    asked
}

fn one(
    ui: &mut Ui<'_>,
    result: &Pushed,
    known: Known<'_>,
    file: &mut impl FnMut(&str) -> Option<String>,
) -> Option<StatsEvent> {
    ui.column().w_fill().gap(space::SMALL).children(|ui| {
        ui.heading(&result.playlist);
        ui.text(format_args!("{} of {} pushed.", result.pushed, count_tracks(result.tracks))).w_fill();
        let more = match (result.confirmed, result.in_order) {
            (None, _) => "Nothing was changed there.",
            (Some(false), _) => {
                "YouTube does not show all of them yet, so they could not be checked. The next push or pull \
                 looks again."
            }
            (Some(true), Some(false)) => "They have another order there.",
            (Some(true), _) => "",
        };
        if !more.is_empty() {
            ui.text(more).w_fill();
        }
        let (right, left_out) = (result.put_right(), result.left_out());
        let title = format!("Had a wrong video before, corrected: {}", right.len());
        let asked = songs(ui, (&title, false), &right, known, file);
        let title = format!("Left out: {}", left_out.len());
        songs(ui, (&title, true), &left_out, known, file).or(asked)
    })
}

/// These songs below `title`, open at first if `open`; nothing if there are none.
fn songs(
    ui: &mut Ui<'_>,
    (title, open): (&str, bool),
    songs: &[&Song],
    known: Known<'_>,
    file: &mut impl FnMut(&str) -> Option<String>,
) -> Option<StatsEvent> {
    let mut asked = None;
    if songs.is_empty() {
        return None;
    }
    ui.key(open, |ui| {
        ui.collapsible(title).default_open(open).children(|ui| {
            for (i, song) in songs.iter().enumerate() {
                asked = ui.key(i, |ui| line(ui, song, known, file(&song.label))).or(asked.take());
            }
        });
    });
    asked
}

/// The song and what was wrong with it, with its menu if it has a `file`.
fn line(ui: &mut Ui<'_>, song: &Song, known: Known<'_>, file: Option<String>) -> Option<StatsEvent> {
    let row = ui.row().w_fill().gap(space::SMALL).items_center();
    let (more, row) = row.children_with_response(|ui| {
        ui.column().w_fill().py(space::HAIR).items_start().children(|ui| {
            ui.text(&song.label).selectable();
            if !song.problem.is_empty() {
                ui.text(&song.problem).muted().text_sm().w_fill().selectable();
            }
        });
        file.is_some().then(|| more_button(ui, &song.label))
    });
    let thing = Thing::labelled(file?, &song.label);
    let menu = row_menu(ui, &row, &more?, || thing.menu(known));
    menu.event.map(|action| StatsEvent::Songs(thing.picked(), action))
}
