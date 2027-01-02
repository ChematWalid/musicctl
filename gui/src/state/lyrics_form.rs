//! The lyrics of a song as a text that can be changed: reading, saving and removing them.

use cpui::Ui;
use serde::Deserialize;

use super::changes::FileChange;
use super::lyrics_times::line_number;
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

/// What `tarab lyrics read` says.
#[derive(Default, Deserialize)]
#[serde(default)]
struct Read {
    /// Who they are from.
    origin_in_words: String,
    can_transcribe_again: bool,
    /// One line each, with its time in front if it has one.
    text: String,
    /// The same with the times of the words; empty if none are known.
    text_with_words: String,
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
    /// The same lyrics with the times of the words, or without them while `by_word`; empty if none are known.
    other: String,
    /// The text shows the times of the words.
    pub by_word: bool,
    /// The line that the cursor goes to, counted from 1.
    pub go_to: Option<usize>,
    /// The line that the cursor is put into without the keyboard going there, counted from 1.
    pub shown: Option<usize>,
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
            other: read.text_with_words,
            go_to: Some(1),
            ..LyricsForm::default()
        }
    }

    pub fn is_changed(&self) -> bool {
        self.now != self.before
    }

    /// Whether the times of the words are known, and so can be shown.
    pub fn has_words(&self) -> bool {
        !self.other.is_empty()
    }

    /// Shows the times of the words, or hides them. Only for a text that is not changed: the change would be lost.
    ///
    /// The cursor, which is at `caret`, stays in its line.
    pub fn turn(&mut self, caret: usize) {
        if self.has_words() && !self.is_changed() {
            self.shown = Some(line_number(&self.now, caret));
            self.before = std::mem::replace(&mut self.other, std::mem::take(&mut self.now));
            self.now.clone_from(&self.before);
            self.by_word = !self.by_word;
            self.status.clear();
        }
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
            form.other.clear();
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_times_of_the_words_are_only_turned_while_nothing_is_typed() {
        let read = Read { text: "one".into(), text_with_words: "<1>one".into(), ..Read::default() };
        let mut form = LyricsForm::new(Named::default(), read);
        form.turn(0);
        assert_eq!((form.now.as_str(), form.by_word, form.is_changed()), ("<1>one", true, false));
        form.now.push('!');
        form.turn(0);
        assert_eq!((form.now.as_str(), form.by_word), ("<1>one!", true));
        form.now.pop();
        form.turn(0);
        assert_eq!((form.now.as_str(), form.by_word, form.is_changed()), ("one", false, false));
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
