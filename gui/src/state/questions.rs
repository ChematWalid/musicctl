//! Questions to the user: yes or no, a line of text, files. The window draws them.

use std::collections::VecDeque;
use std::path::PathBuf;

use cpui::{FileDialog, FileDialogOutcome, Ui};

use super::model::Model;
use super::problem::Problem;
use super::secrets::Asked;
use super::shared::{Shared, Task};

/// Ids of the dialogs.
pub const QUESTION: &str = "question";
pub const PROMPT: &str = "prompt";
const FILES: &str = "files";

type UseFiles = Box<dyn FnOnce(&mut Model, &mut Ui<'_>, Vec<PathBuf>) + Send>;
type UseText = Box<dyn FnMut(&mut Model, &mut Ui<'_>, String) + Send>;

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
    run: Option<UseText>,
}

/// What the user is asked now.
#[derive(Default)]
pub struct Questions {
    /// A dialog of any kind is in front of the page.
    pub in_front: bool,
    pub question: Option<Question>,
    /// What is asked after it: another question under the pointer would take its answer.
    next: VecDeque<Question>,
    pub prompt: Option<Prompt>,
    /// A key or password.
    pub secret: Option<Asked>,
    /// How often one was asked for.
    pub secrets_asked: u64,
    files: Option<UseFiles>,
    waiting: Option<&'static str>,
    refused: Option<(&'static str, Problem)>,
}

impl Questions {
    /// What waits for files, as no test has a file dialog.
    #[cfg(test)]
    pub fn take_files(&mut self) -> Option<UseFiles> {
        self.files.take()
    }

    pub fn refused(&self, dialog: &str) -> Option<&str> {
        self.why_refused(dialog).map(|why| why.text.as_str())
    }

    /// The same with what is known about it.
    pub fn why_refused(&self, dialog: &str) -> Option<&Problem> {
        self.refused.as_ref().filter(|(refused, _)| *refused == dialog).map(|(_, why)| why)
    }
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
        self.questions.next.push_back(Question { title, text, confirm: confirm.into(), run: Box::new(run) });
        self.ask_next(ui);
    }

    /// Asks the next question once the one before is answered. For every frame.
    pub fn ask_next(&mut self, ui: &mut Ui<'_>) {
        if !ui.is_dialog_open(QUESTION)
            && let Some(next) = self.questions.next.pop_front()
        {
            self.questions.question = Some(next);
            ui.open_dialog(QUESTION);
            ui.request_repaint();
        }
    }

    /// Asks for a line of text, at first `value`, and gives it to `run`.
    pub fn prompt(
        &mut self,
        ui: &mut Ui<'_>,
        title: impl Into<String>,
        label: &str,
        value: impl Into<String>,
        confirm: &str,
        run: impl FnMut(&mut Model, &mut Ui<'_>, String) + Send + 'static,
    ) {
        self.questions.prompt = Some(Prompt {
            title: title.into(),
            label: label.into(),
            value: value.into(),
            confirm: confirm.into(),
            run: Some(Box::new(run)),
        });
        ui.open_dialog(PROMPT);
    }

    pub fn answer_prompt(&mut self, ui: &mut Ui<'_>) {
        let Some(asked) = &mut self.questions.prompt else { return };
        let Some(mut run) = asked.run.take() else { return };
        let value = asked.value.trim().to_owned();
        self.questions.refused = None;
        self.later(ui, move |model, ui| {
            run(model, ui, value);
            if let Some(asked) = &mut model.shared.questions.prompt
                && asked.run.is_none()
            {
                asked.run = Some(run);
                model.shared.close_when_done(PROMPT);
            }
        });
    }

    pub fn close_prompt(&mut self, ui: &mut Ui<'_>) {
        self.questions.prompt = None;
        ui.close_dialog(PROMPT);
    }

    pub fn close_when_done(&mut self, dialog: &'static str) {
        self.questions.refused = None;
        self.questions.waiting = Some(dialog);
    }

    pub fn follow_dialog(&mut self, ui: &mut Ui<'_>) {
        self.questions.refused.take_if(|(dialog, _)| !ui.is_dialog_open(*dialog));
        let Some(dialog) = self.questions.waiting.filter(|dialog| ui.is_dialog_open(*dialog)) else {
            self.questions.waiting = None;
            return;
        };
        if let Some(error) = self.error.take() {
            self.questions.refused = Some((dialog, error));
            self.questions.waiting = None;
        } else if !self.editing {
            self.questions.waiting = None;
            ui.close_dialog(dialog);
        }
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
                let mut run = Some(run);
                self.prompt(ui, "Choose a file or folder", "Full path", "", "OK", move |model, ui, path| {
                    let path = PathBuf::from(path);
                    if !path.is_absolute() {
                        model.shared.error = Some(format!("Not a full path: {}", path.display()).into());
                    } else if let Some(run) = run.take() {
                        model.shared.close_prompt(ui);
                        run(model, ui, vec![path]);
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
