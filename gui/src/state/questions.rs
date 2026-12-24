//! Questions to the user: yes or no, a line of text, files. The window draws them.

use std::path::PathBuf;

use cpui::{FileDialog, FileDialogOutcome, Ui};

use super::model::Model;
use super::secrets::Asked;
use super::shared::{Shared, Task};

/// Ids of the dialogs.
pub const QUESTION: &str = "question";
pub const PROMPT: &str = "prompt";
const FILES: &str = "files";

type UseFiles = Box<dyn FnOnce(&mut Model, &mut Ui<'_>, Vec<PathBuf>) + Send>;
type UseText = Box<dyn FnOnce(&mut Model, &mut Ui<'_>, String) + Send>;

/// Asks before something is destroyed or replaced.
pub struct Question {
    pub title: String,
    pub text: String,
    pub confirm: String,
    pub run: Task,
}

/// Asks for a line of text.
pub struct Prompt {
    pub title: String,
    pub label: String,
    pub value: String,
    pub confirm: String,
    pub run: UseText,
}

/// What the user is asked now.
#[derive(Default)]
pub struct Questions {
    pub question: Option<Question>,
    pub prompt: Option<Prompt>,
    /// A key or password.
    pub secret: Option<Asked>,
    /// How often one was asked for.
    pub secrets_asked: u64,
    files: Option<UseFiles>,
}

impl Shared {
    /// Asks before `run`.
    pub fn ask(
        &mut self,
        ui: &mut Ui<'_>,
        title: impl Into<String>,
        text: impl Into<String>,
        confirm: &str,
        run: impl FnOnce(&mut Model, &mut Ui<'_>) + Send + 'static,
    ) {
        let (title, text) = (title.into(), text.into());
        self.questions.question = Some(Question { title, text, confirm: confirm.into(), run: Box::new(run) });
        ui.open_dialog(QUESTION);
    }

    /// Asks for a line of text, at first `value`, and gives it to `run`.
    pub fn prompt(
        &mut self,
        ui: &mut Ui<'_>,
        title: impl Into<String>,
        label: &str,
        value: impl Into<String>,
        confirm: &str,
        run: impl FnOnce(&mut Model, &mut Ui<'_>, String) + Send + 'static,
    ) {
        self.questions.prompt = Some(Prompt {
            title: title.into(),
            label: label.into(),
            value: value.into(),
            confirm: confirm.into(),
            run: Box::new(run),
        });
        ui.open_dialog(PROMPT);
    }

    /// Lets the user choose files, and gives them to `run`.
    pub fn choose(
        &mut self,
        ui: &mut Ui<'_>,
        dialog: FileDialog,
        run: impl FnOnce(&mut Model, &mut Ui<'_>, Vec<PathBuf>) + Send + 'static,
    ) {
        self.questions.files = Some(Box::new(run));
        ui.show_file_dialog(FILES, dialog);
    }

    /// Passes on the files that were chosen.
    ///
    /// Without a file dialog on this desktop, the path is typed. A path that is not full is refused: the
    /// server would look for it in the folder where it was started.
    pub fn chosen(&mut self, ui: &mut Ui<'_>) {
        let files = match ui.file_dialog_outcome(FILES) {
            None => return,
            Some(FileDialogOutcome::Chosen(files)) => Some(files.to_vec()),
            Some(FileDialogOutcome::Cancelled) => Some(Vec::new()),
            Some(_) => None,
        };
        match (self.questions.files.take(), files) {
            (Some(run), Some(files)) if !files.is_empty() => {
                self.later(ui, move |model, ui| run(model, ui, files));
            }
            (Some(run), None) => {
                self.prompt(ui, "Choose a file or folder", "Full path", "", "OK", move |model, ui, path| {
                    let path = PathBuf::from(path);
                    if path.is_absolute() {
                        run(model, ui, vec![path]);
                    } else {
                        model.shared.error = Some(format!("Not a full path: {}", path.display()).into());
                    }
                });
            }
            _ => {}
        }
    }
}

#[cfg(test)]
impl Shared {
    /// Chooses `files` in the dialog that is open: a test has no real one.
    pub fn choose_there(&mut self, files: Vec<PathBuf>) {
        let run = self.questions.files.take().expect("a file dialog is open");
        self.send(Box::new(move |model, ui| run(model, ui, files)));
    }
}
