//! The dialog for the lyrics of one song: a text, and the song to put times into it by ear.

use std::time::Duration;

use cpui::accesskit::Role;
use cpui::{IconName, Key, Response, Shortcut, Ui};

use super::dialogs::staying_buttons;
use super::own_keys::take_keys;
use super::problem::problem;
use crate::state::lyrics_form::{EDIT_LYRICS, LyricsForm, line_start, line_time};
use crate::state::problem::Problem;
use crate::text::clock;
use crate::theme::{grown_by_text, size, space};

const HELP: &str =
    "Times are minutes, seconds and hundredths. Without any, the lyrics do not follow the music.";
const PLAY_FIRST: &str = "Play the song first";
/// How often the position is drawn while the song plays.
const TICK: Duration = Duration::from_millis(200);

/// What the player does with the song of the dialog.
#[derive(Clone, Copy, Default)]
pub struct Heard {
    /// In seconds; `None` if another song or none is in the player.
    pub position: Option<f64>,
    pub playing: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FormEvent {
    /// Play the song, or pause it.
    Play,
    Save,
    Remove,
    /// Listen to the song again.
    WriteAgain,
}

/// It stays open until what was asked for is done. While `busy`, nothing can be changed. `refused` says why it could
/// not be.
pub fn lyrics_form(
    ui: &mut Ui<'_>,
    form: &mut LyricsForm,
    heard: Heard,
    (busy, refused): (bool, Option<&Problem>),
) -> Option<FormEvent> {
    let dialog = ui.dialog(EDIT_LYRICS).title(format_args!("Lyrics of {}", form.song.title));
    dialog
        .children(|ui| {
            take_keys();
            let saves = ui.input().command && ui.take_key(Key::Enter);
            let file = form.song.file.clone();
            let (event, height) = ui.key(&file, |ui| {
                let all = ui.column().w_fill().gap(space::MEDIUM);
                let ((event, field), all) =
                    all.children_with_response(|ui| parts(ui, form, heard, (busy, refused)));
                (event, all.rect().h - field.rect().h)
            });
            if (height - form.around).abs() > 1.0 {
                form.around = height;
                ui.request_repaint();
            }
            event.or((saves && form.is_ready() && !busy).then_some(FormEvent::Save))
        })
        .flatten()
}

fn parts(
    ui: &mut Ui<'_>,
    form: &mut LyricsForm,
    heard: Heard,
    (busy, refused): (bool, Option<&Problem>),
) -> (Option<FormEvent>, Response) {
    ui.text(&form.origin).muted().w_fill();
    let field = text(ui, form);
    go_to_line(ui, form, &field, refused);
    let played = by_ear(ui, form, &field, heard);
    match refused {
        Some(why) => problem(ui, &why.text),
        None => drop(ui.text(HELP).muted().text_sm().w_fill()),
    }
    (buttons(ui, form, &field, busy).or(played), field)
}

/// It takes the height that the rest leaves, and at least three lines.
fn text(ui: &mut Ui<'_>, form: &mut LyricsForm) -> Response {
    let theme = ui.theme();
    let room = ui.window_size().1 - size::AROUND_FORM - grown_by_text(&theme, size::FORM_TITLE) - form.around;
    let least = grown_by_text(&theme, size::LYRICS_MIN);
    let field = ui.textarea(&mut form.now).w_fill().h(room.min(size::VERSIONS_MAX).max(least));
    let field = field.placeholder("Type or paste the lyrics, one line each.").autofocus();
    field.aria_label("Lyrics").aria_description(format_args!("{}. {HELP}", form.origin)).response()
}

/// Puts the cursor where the text begins, or in the line that an error is about.
fn go_to_line(ui: &mut Ui<'_>, form: &mut LyricsForm, field: &Response, refused: Option<&Problem>) {
    let wrong = refused.map_or(0, |why| why.line);
    if wrong != form.told {
        form.told = wrong;
        form.go_to = (wrong > 0).then_some(wrong);
    }
    if let Some(line) = form.go_to.take() {
        let at = line_start(&form.now, line);
        ui.select_text(field, at..at);
        ui.focus(field);
    }
}

/// The song, and the button that puts its time in front of the line with the cursor.
fn by_ear(ui: &mut Ui<'_>, form: &mut LyricsForm, field: &Response, heard: Heard) -> Option<FormEvent> {
    let key = Shortcut::command('t');
    let mut sets = ui.shortcut_pressed(key);
    let mut event = None;
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        let (name, icon) = if heard.playing { ("Pause", IconName::Pause) } else { ("Play", IconName::Play) };
        if ui.button(name).icon(icon).outline().clicked() {
            event = Some(FormEvent::Play);
        }
        if let Some(position) = heard.position {
            ui.text(clock(position)).tabular_nums(true).text_sm();
        }
        let set = ui.button("Set the time of this line").outline().disabled(heard.position.is_none());
        let about = if heard.position.is_some() { "For the line with the cursor" } else { PLAY_FIRST };
        sets |= set.tooltip(format_args!("{about} ({key})")).aria_description(about).clicked();
        let says = if heard.position.is_some() { form.status.as_str() } else { PLAY_FIRST };
        ui.text(says).muted().text_sm().w_fill().truncate().aria_role(Role::Status).aria_label(says);
    });
    if let Some(position) = heard.position.filter(|_| sets)
        && let Some(cursor) = ui.text_selection(field)
    {
        let time = line_time(&form.now, cursor.caret, position);
        ui.replace_text(field, time.range, &time.text);
        ui.select_text(field, time.next..time.next);
        ui.focus(field);
        form.status = time.says;
    }
    if heard.playing {
        ui.request_repaint_after(TICK);
    }
    event
}

/// What can be done with the lyrics as a whole would lose what is typed, so then there is only the way back to them.
fn buttons(ui: &mut Ui<'_>, form: &LyricsForm, field: &Response, busy: bool) -> Option<FormEvent> {
    let mut event = None;
    ui.row().w_fill().gap(space::SMALL).children(|ui| {
        if form.is_changed() {
            if ui.button("Discard changes").outline().disabled(busy).clicked() {
                ui.replace_text(field, 0..form.now.len(), &form.before);
                ui.focus(field);
            }
        } else if !form.before.is_empty() {
            if ui.button("Remove lyrics").outline().disabled(busy).clicked() {
                event = Some(FormEvent::Remove);
            }
            if form.can_write_again && ui.button("Write down again…").outline().disabled(busy).clicked() {
                event = Some(FormEvent::WriteAgain);
            }
        }
        if staying_buttons(ui, EDIT_LYRICS, "Save", form.is_ready() && !busy) {
            event = Some(FormEvent::Save);
        }
    });
    event
}
