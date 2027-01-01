//! The lyrics of a song as a text that can be changed: reading, saving and removing them.

use std::ops::Range;

use cpui::Ui;
use serde::Deserialize;

use super::changes::FileChange;
use super::message::{close_message, message};
use super::model::Model;
use super::picked::Named;
use super::shared::Shared;
use super::undo::Undo;
use crate::args;
use crate::nav::Command;

/// Id of the dialog.
pub const EDIT_LYRICS: &str = "edit-lyrics";
/// What the buttons and the menus call it.
pub const EDIT: &str = "Edit lyrics…";
/// The message about changes that are not saved.
const KEPT: &str = "kept-lyrics";

const HUNDREDTHS: u64 = 100;
const MINUTE: u64 = 60 * HUNDREDTHS;

/// What `tarab lyrics read` says.
#[derive(Default, Deserialize)]
#[serde(default)]
struct Read {
    /// Who they are from.
    origin_in_words: String,
    can_transcribe_again: bool,
    /// One line each, with its time in front if it has one.
    text: String,
}

/// What the dialog is filled with.
#[derive(Default)]
pub struct LyricsForm {
    pub song: Named,
    /// Who the lyrics are from.
    pub origin: String,
    /// A program wrote them down, which can listen again.
    pub can_write_again: bool,
    /// What the file says.
    pub before: String,
    pub now: String,
    /// The line that the cursor goes to, counted from 1.
    pub go_to: Option<usize>,
    /// The line that the last error was about.
    pub told: usize,
    /// What became of the last time that was set.
    pub status: String,
    /// The height of all but the text, as it was drawn last.
    pub around: f32,
}

impl LyricsForm {
    fn new(song: Named, read: Read) -> LyricsForm {
        LyricsForm {
            song,
            origin: read.origin_in_words,
            can_write_again: read.can_transcribe_again,
            before: read.text.clone(),
            now: read.text,
            go_to: Some(1),
            ..LyricsForm::default()
        }
    }

    pub fn is_changed(&self) -> bool {
        self.now != self.before
    }

    pub fn is_ready(&self) -> bool {
        self.is_changed() && !self.now.trim().is_empty()
    }
}

/// The form of the dialog, and those with changes that wait.
#[derive(Default)]
pub struct LyricsForms {
    pub form: LyricsForm,
    waiting: Vec<LyricsForm>,
    is_open: bool,
    /// The song that a message offers to go on with.
    offered: Option<Named>,
}

impl LyricsForms {
    /// The songs whose lyrics were changed and not saved.
    pub fn unsaved(&self) -> impl Iterator<Item = &Named> {
        self.waiting.iter().chain([&self.form]).filter(|form| form.is_changed()).map(|form| &form.song)
    }

    /// Puts `form` into the dialog. Changes of another song that are there wait.
    fn show(&mut self, form: LyricsForm) {
        let before = std::mem::replace(&mut self.form, form);
        if before.is_changed() {
            self.waiting.push(before);
        }
    }

    /// Whether there are changes of `file` to go on with, which are in the dialog then.
    fn resume(&mut self, file: &str) -> bool {
        if let Some(at) = self.waiting.iter().position(|form| form.song.file == file) {
            let form = self.waiting.remove(at);
            self.show(form);
        }
        self.form.song.file == file && self.form.is_changed()
    }

    /// The file says `text` now.
    fn saved(&mut self, file: &str, text: &str) {
        for form in self.waiting.iter_mut().chain([&mut self.form]).filter(|form| form.song.file == file) {
            text.clone_into(&mut form.before);
        }
        self.waiting.retain(LyricsForm::is_changed);
    }

    /// Says what is not saved when the dialog was closed. For every frame.
    pub fn follow(&mut self, ui: &mut Ui<'_>) {
        let is_open = ui.is_dialog_open(EDIT_LYRICS);
        let was_open = std::mem::replace(&mut self.is_open, is_open);
        if was_open && !is_open && self.form.is_changed() {
            let song = self.form.song.clone();
            message(ui, format_args!("Your changes to the lyrics of {} are not saved", song.title))
                .action("Go on", Command::GoOnWithLyrics)
                .key(KEPT);
            self.offered = Some(song);
        }
    }
}

impl Model {
    /// Opens the dialog for the lyrics of `song`, with changes that were not saved if there are some.
    pub fn edit_lyrics(&mut self, ui: &mut Ui<'_>, song: Named) {
        close_message(ui, KEPT);
        if self.forms.lyrics.resume(&song.file) {
            ui.open_dialog(EDIT_LYRICS);
            return;
        }
        let args = args!["lyrics", "read", "--", song.file.as_str()];
        self.shared.call(
            ui,
            move |client| client.command(&args)?.data_or_problem::<Read>(),
            |model, ui, read| match read {
                Ok(read) => {
                    model.forms.lyrics.show(LyricsForm::new(song, read));
                    ui.open_dialog(EDIT_LYRICS);
                }
                Err(error) => model.shared.error = Some(error),
            },
        );
    }

    /// Opens it again for the song that the last message was about.
    pub fn go_on_with_lyrics(&mut self, ui: &mut Ui<'_>) {
        if let Some(song) = self.forms.lyrics.offered.take() {
            self.edit_lyrics(ui, song);
        }
    }
}

impl Shared {
    /// Writes what was typed. The dialog stays open when that fails.
    pub fn save_lyrics(&mut self, ui: &Ui<'_>, form: &mut LyricsForm) {
        form.told = 0;
        let (file, text) = (form.song.file.clone(), form.now.clone());
        let args = args!["lyrics", "edit", format!("--text={text}"), "--", file.as_str()];
        self.change_lyrics(ui, (args, format!("Saved the lyrics of {}", form.song.title)), file, text);
    }

    pub fn remove_lyrics(&mut self, ui: &Ui<'_>, song: &Named) {
        let args = args!["lyrics", "remove", "--", song.file.as_str()];
        let done = format!("Removed the lyrics of {}", song.title);
        self.change_lyrics(ui, (args, done), song.file.clone(), String::new());
    }

    /// The file says `text` after it.
    fn change_lyrics(
        &mut self,
        ui: &Ui<'_>,
        (args, done): (Vec<String>, String),
        file: String,
        text: String,
    ) {
        let change = FileChange { args, done, next: "Undo", undo: Undo::Lyrics(file.clone()) };
        self.change_file(ui, change, move |model, ui| {
            model.forms.lyrics.saved(&file, &text);
            model.read_lyrics_again(ui, &[file]);
        });
        self.close_when_done(EDIT_LYRICS);
    }

    /// Makes the lyrics of `file` what they were before the last change.
    pub fn undo_lyrics(&mut self, ui: &Ui<'_>, file: String) {
        let (args, done) =
            (args!["undo", format!("--lyrics={file}")], "The lyrics are as they were".to_owned());
        let change = FileChange { args, done, next: "Redo", undo: Undo::Lyrics(file.clone()) };
        self.change_file(ui, change, move |model, ui| model.read_lyrics_again(ui, &[file]));
    }

    /// Asks whether to listen to `song` again, which replaces its lyrics.
    pub fn ask_to_write_again(&mut self, ui: &mut Ui<'_>, song: Named) {
        ui.close_dialog(EDIT_LYRICS);
        let title = format!("Write down the lyrics of {} again?", song.title);
        let text = "Tarab listens to the song again, which takes a while, and replaces these lyrics.";
        self.ask(ui, title, text, "Write them down again", |model, ui| {
            model.shared.write_lyrics(ui, song, true)
        });
    }
}

/// A time to be written in front of a line.
#[derive(Debug, PartialEq)]
pub struct LineTime {
    /// What it takes the place of: the time that is there, or nothing.
    pub range: Range<usize>,
    pub text: String,
    /// Where the cursor goes after it: to the next line, or to the end of the last one.
    pub next: usize,
    pub says: String,
}

/// The time `seconds` for the line of `text` that the cursor at `caret` is in.
pub fn line_time(text: &str, caret: usize, seconds: f64) -> LineTime {
    let before = text.get(..caret).unwrap_or(text);
    let start = before.rfind('\n').map_or(0, |at| at + 1);
    let line = text[start..].split('\n').next().unwrap_or_default();
    let old = time_in_front(line);
    let at = (seconds.max(0.0) * HUNDREDTHS as f64).round() as u64;
    let (minutes, rest, hundredths) = (at / MINUTE, at % MINUTE / HUNDREDTHS, at % HUNDREDTHS);
    let time = format!("[{minutes:02}:{rest:02}.{hundredths:02}] ");
    let end = start + line.len() - old + time.len();
    let is_last = start + line.len() == text.len();
    let number = before.matches('\n').count() + 1;
    LineTime {
        range: start..start + old,
        next: if is_last { end } else { end + 1 },
        text: time,
        says: format!("Line {number} begins at {minutes}:{rest:02}.{hundredths:02}"),
    }
}

/// How long the time in front of `line` is, with the spaces after it.
fn time_in_front(line: &str) -> usize {
    let time = line.trim_start().strip_prefix('[').and_then(|rest| rest.split_once(']'));
    let is_time = |it: &str| it.contains(':') && it.chars().all(|c| c.is_ascii_digit() || ":.".contains(c));
    match time {
        Some((time, words)) if is_time(time) => line.len() - words.trim_start().len(),
        _ => 0,
    }
}

/// Where the line `number` of `text` begins, counted from 1.
pub fn line_start(text: &str, number: usize) -> usize {
    text.split_inclusive('\n').take(number.saturating_sub(1)).map(str::len).sum()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_time_goes_in_front_of_its_line_and_the_cursor_to_the_next() {
        let set = |text: &str, caret: usize, seconds: f64| {
            let time = line_time(text, caret, seconds);
            let mut text = text.to_owned();
            text.replace_range(time.range, &time.text);
            (text, time.next, time.says)
        };
        let (text, next, says) = set("one\ntwo", 2, 21.0);
        assert_eq!((text.as_str(), next), ("[00:21.00] one\ntwo", 15));
        assert_eq!(says, "Line 1 begins at 0:21.00");
        let (text, next, says) = set(&text, next, 62.345);
        assert_eq!((text.as_str(), next), ("[00:21.00] one\n[01:02.35] two", text.len()));
        assert_eq!(says, "Line 2 begins at 1:02.35");
        assert_eq!(set("[00:21.00]  ليل", 14, 3.0).0, "[00:03.00] ليل", "in place of the one that is there");
        assert_eq!(set("[Chorus]\n", 3, 3.0).0, "[00:03.00] [Chorus]\n");
        assert_eq!(set("", 0, 3.0), ("[00:03.00] ".into(), 11, "Line 1 begins at 0:03.00".into()));
    }

    #[test]
    fn a_line_is_found_by_its_number() {
        assert_eq!([1, 2, 3, 9].map(|number| line_start("ab\n\ncd", number)), [0, 3, 4, 6]);
    }

    #[test]
    fn changes_wait_while_another_song_is_open() {
        let song = |file: &str| Named { file: file.into(), ..Named::default() };
        let form =
            |file: &str, now: &str| LyricsForm { song: song(file), now: now.into(), ..LyricsForm::default() };
        let mut forms = LyricsForms::default();
        forms.show(form("a", "typed"));
        forms.show(form("b", ""));
        assert_eq!(forms.unsaved().map(|song| song.file.as_str()).collect::<Vec<_>>(), ["a"]);
        assert!(!forms.resume("b"), "nothing was typed there");
        assert!(forms.resume("a") && forms.form.now == "typed");
        forms.saved("a", "typed");
        assert_eq!(forms.unsaved().count(), 0);
    }
}
