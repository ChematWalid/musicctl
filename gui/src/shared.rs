//! What all screens use: calls to musicctl, playlists, changes with undo, and questions to the user.

use std::path::PathBuf;
use std::sync::Arc;
use std::sync::mpsc::{Receiver, Sender, channel};

use cpui::{FileDialog, FileDialogOutcome, Ui};
use serde::de::DeserializeOwned;
use serde_json::Value;

use crate::app::{Command, Gui};
use crate::args;
use crate::client::{Client, Envelope, read};
use crate::jobs::Jobs;
use crate::library::{Playlist, Source};

const QUESTION: &str = "question";
const PROMPT: &str = "prompt";
const FILES: &str = "files";

/// Runs on the UI thread in a later frame.
pub type Task = Box<dyn FnOnce(&mut Gui, &mut Ui<'_>) + Send>;

pub struct Shared {
    client: Arc<dyn Client>,
    sender: Sender<Task>,
    pub playlists: Loaded<Vec<Playlist>>,
    pub jobs: Jobs,
    /// Why the last action failed.
    pub error: Option<String>,
    /// Why musicctl does not answer now.
    pub offline: Option<String>,
    /// A playlist is being changed.
    pub editing: bool,
    /// The playlist that Undo restores.
    pub undo: Option<String>,
    /// Playlists or tracks may have changed since they were read.
    pub stale: bool,
    question: Option<Question>,
    prompt: Option<Prompt>,
    files: Option<UseFiles>,
}

type UseFiles = Box<dyn FnOnce(&mut Gui, &mut Ui<'_>, Vec<PathBuf>) + Send>;
type UseText = Box<dyn FnOnce(&mut Gui, &mut Ui<'_>, String) + Send>;

/// Asks before something is destroyed or replaced.
struct Question {
    title: String,
    text: String,
    confirm: String,
    run: Task,
}

/// Asks for a line of text.
struct Prompt {
    title: String,
    label: String,
    value: String,
    confirm: String,
    run: UseText,
}

impl Shared {
    pub fn new(client: Arc<dyn Client>) -> (Shared, Receiver<Task>) {
        let (sender, inbox) = channel();
        let shared = Shared {
            client,
            sender,
            playlists: Loaded::default(),
            jobs: Jobs::default(),
            error: None,
            offline: None,
            editing: false,
            undo: None,
            stale: false,
            question: None,
            prompt: None,
            files: None,
        };
        (shared, inbox)
    }

    /// Forwards what musicctl reports to [`Gui::event`].
    pub fn listen(&self, ui: &Ui<'_>) {
        let (client, sender, waker) = (self.client.clone(), self.sender.clone(), ui.waker());
        std::thread::spawn(move || {
            client.listen(&|event| {
                // Sending fails only when the window is gone.
                let _ = sender.send(Box::new(|gui, ui| gui.event(ui, event)));
                waker.wake();
            });
        });
    }

    /// Runs `work` on another thread, then `then` with its result in a later frame.
    pub fn call<T: Send + 'static>(
        &self,
        ui: &Ui<'_>,
        work: impl FnOnce(&dyn Client) -> T + Send + 'static,
        then: impl FnOnce(&mut Gui, &mut Ui<'_>, T) + Send + 'static,
    ) {
        let (client, sender, waker) = (self.client.clone(), self.sender.clone(), ui.waker());
        std::thread::spawn(move || {
            let result = work(&*client);
            let _ = sender.send(Box::new(|gui, ui| then(gui, ui, result)));
            waker.wake();
        });
    }

    /// Runs `task` when the screen that asks for it is drawn, with access to all others.
    pub fn later(&self, ui: &mut Ui<'_>, task: impl FnOnce(&mut Gui, &mut Ui<'_>) + Send + 'static) {
        let _ = self.sender.send(Box::new(task));
        ui.request_repaint();
    }

    /// Fills `slot`, which `find` finds again when the answer arrives.
    pub fn load<T: Send + 'static>(
        &self,
        ui: &Ui<'_>,
        slot: &mut Loaded<T>,
        find: fn(&mut Gui) -> &mut Loaded<T>,
        work: impl FnOnce(&dyn Client) -> Result<T, String> + Send + 'static,
    ) {
        let request = slot.begin();
        self.call(ui, work, move |gui, _, result| find(gui).finish(request, result.into()));
    }

    /// Fills `slot` with the data of a command line.
    pub fn read<T: DeserializeOwned + Send + 'static>(
        &self,
        ui: &Ui<'_>,
        slot: &mut Loaded<T>,
        find: fn(&mut Gui) -> &mut Loaded<T>,
        args: Vec<String>,
    ) {
        let request = slot.begin();
        let work = move |client: &dyn Client| answer(client.command(&args));
        self.call(ui, work, move |gui, _, answer| find(gui).finish(request, answer));
    }

    /// Like [`read`](Self::read), for a command that takes long.
    pub fn read_job<T: DeserializeOwned + Send + 'static>(
        &mut self,
        ui: &Ui<'_>,
        title: impl Into<String>,
        slot: &mut Loaded<T>,
        find: fn(&mut Gui) -> &mut Loaded<T>,
        args: Vec<String>,
    ) {
        let request = slot.begin();
        self.start(ui, title, args, move |gui, _, result| find(gui).finish(request, answer(result)));
    }

    /// Runs a command that cannot be undone, and says `done`.
    pub fn act(&mut self, ui: &Ui<'_>, args: Vec<String>, done: impl Into<String>) {
        self.act_then(ui, args, done, |_, _| {});
    }

    pub fn act_then(
        &mut self,
        ui: &Ui<'_>,
        args: Vec<String>,
        done: impl Into<String>,
        then: impl FnOnce(&mut Gui, &mut Ui<'_>) + Send + 'static,
    ) {
        self.editing = true;
        let done = done.into();
        self.call(
            ui,
            move |client| client.command(&args),
            move |gui, ui, result| {
                gui.shared.editing = false;
                gui.shared.stale = true;
                match result {
                    Ok(e) if e.ok => {
                        let toast = ui.toast(done).success();
                        drop(match e.meta.warnings.as_slice() {
                            [] => toast,
                            warnings => toast.description(warnings.join("\n")).persistent(),
                        });
                        then(gui, ui);
                    }
                    Ok(e) => gui.shared.error = Some(e.message()),
                    Err(error) => gui.shared.error = Some(error),
                }
            },
        );
    }

    /// Runs a command that changes `playlist`; its toast offers to undo that.
    pub fn edit(&mut self, ui: &Ui<'_>, playlist: &str, args: Vec<String>, done: impl Into<String>) {
        self.edit_then(ui, playlist, args, done, |_, _, _| {});
    }

    /// `then` gets the playlist's name as it was saved.
    pub fn edit_then(
        &mut self,
        ui: &Ui<'_>,
        playlist: &str,
        args: Vec<String>,
        done: impl Into<String>,
        then: impl FnOnce(&mut Gui, &mut Ui<'_>, String) + Send + 'static,
    ) {
        self.editing = true;
        let (playlist, done) = (playlist.to_owned(), done.into());
        self.call(
            ui,
            move |client| client.command(&args),
            move |gui, ui, result| {
                let saved = result.as_ref().ok().and_then(|e| e.data["playlist"].as_str());
                let saved = saved.unwrap_or(&playlist).to_owned();
                if gui.shared.edited(ui, saved.clone(), &done, "Undo", result) {
                    then(gui, ui, saved);
                }
            },
        );
    }

    /// Restores the playlist changed last; a second time, the change itself.
    pub fn undo(&mut self, ui: &mut Ui<'_>) {
        if let Some(playlist) = self.undo.clone()
            && !self.editing
        {
            self.undo_in(ui, playlist, "Redo");
        }
    }

    /// Restores `playlist` as it was before its last change.
    pub fn undo_in(&mut self, ui: &mut Ui<'_>, playlist: String, next: &'static str) {
        self.editing = true;
        let args = args!["undo", "--", playlist.as_str()];
        self.call(
            ui,
            move |client| client.command(&args),
            move |gui, ui, result| {
                let restored = result.as_ref().ok().and_then(|e| e.data["playlist"].as_str());
                let restored = restored.unwrap_or(&playlist).to_owned();
                let done = format!("Undid the last change of {restored}");
                if gui.shared.edited(ui, restored.clone(), &done, next, result)
                    && restored != playlist
                    && gui.browse.source == Source::Playlist(playlist)
                {
                    gui.open(ui, Source::Playlist(restored));
                }
            },
        );
    }

    /// Offers to undo a change that a job made to `playlist`.
    pub fn changed(&mut self, ui: &mut Ui<'_>, playlist: &str, done: &str) {
        self.stale = true;
        self.undo = Some(playlist.to_owned());
        ui.toast(format_args!("Finished: {done}")).success().action("Undo", Command::Undo).key("edit");
    }

    /// Reports a finished change; false when it failed.
    fn edited(
        &mut self,
        ui: &mut Ui<'_>,
        playlist: String,
        done: &str,
        next: &str,
        result: Result<Envelope, String>,
    ) -> bool {
        self.editing = false;
        // Also after an error: part of the change may have been made.
        self.stale = true;
        match result.and_then(|e| if e.ok { Ok(e) } else { Err(e.message()) }) {
            Ok(envelope) => {
                self.undo = Some(playlist);
                let mut notes = envelope.meta.warnings.clone();
                notes.extend(counts(&envelope.data));
                let keep = !envelope.meta.warnings.is_empty();
                // One key: an older toast would undo the newer change.
                let toast = ui.toast(done).success().action(next, Command::Undo).key("edit");
                let toast = if notes.is_empty() { toast } else { toast.description(notes.join("\n")) };
                if keep {
                    toast.persistent();
                }
                true
            }
            Err(error) => {
                self.error = Some(error);
                false
            }
        }
    }

    /// Plays music in the background until it ends or the window closes.
    pub fn play(&mut self, ui: &Ui<'_>, args: Vec<String>) {
        self.call(
            ui,
            move |client| {
                let envelope = client.command(&args)?;
                if let Some(player) = envelope.started_player() {
                    client.own_player(player);
                }
                if envelope.ok { Ok(envelope.meta.warnings) } else { Err(envelope.message()) }
            },
            |gui, ui, result| match result {
                Ok(warnings) => {
                    for warning in warnings {
                        ui.toast(warning).warning();
                    }
                    gui.shared.control(ui, args!["status"]);
                }
                Err(error) => gui.shared.error = Some(error),
            },
        );
    }

    /// See [`Client::own_player`].
    pub fn own_player(&self, player: &str) {
        self.client.own_player(player);
    }

    /// `musicctl player ACTION`.
    pub fn control(&mut self, ui: &Ui<'_>, action: Vec<String>) {
        let args = [args!["player"], action].concat();
        self.call(
            ui,
            move |client| client.command(&args)?.data(),
            |gui, ui, result| match result {
                Ok(playback) => gui.player.update(ui, playback),
                Err(error) => {
                    ui.toast(error).danger().key("player");
                }
            },
        );
    }

    /// Asks before `run`.
    pub fn ask(
        &mut self,
        ui: &mut Ui<'_>,
        title: impl Into<String>,
        text: impl Into<String>,
        confirm: &str,
        run: impl FnOnce(&mut Gui, &mut Ui<'_>) + Send + 'static,
    ) {
        let (title, text) = (title.into(), text.into());
        self.question = Some(Question { title, text, confirm: confirm.into(), run: Box::new(run) });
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
        run: impl FnOnce(&mut Gui, &mut Ui<'_>, String) + Send + 'static,
    ) {
        self.prompt = Some(Prompt {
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
        run: impl FnOnce(&mut Gui, &mut Ui<'_>, Vec<PathBuf>) + Send + 'static,
    ) {
        self.files = Some(Box::new(run));
        ui.show_file_dialog(FILES, dialog);
    }

    fn chosen(&mut self, ui: &mut Ui<'_>) {
        let files = match ui.file_dialog_outcome(FILES) {
            None => return,
            Some(FileDialogOutcome::Chosen(files)) => Some(files.to_vec()),
            Some(FileDialogOutcome::Cancelled) => Some(Vec::new()),
            Some(_) => None,
        };
        match (self.files.take(), files) {
            (Some(run), Some(files)) if !files.is_empty() => {
                self.later(ui, move |gui, ui| run(gui, ui, files));
            }
            // This desktop has no file dialog.
            (Some(run), None) => {
                self.prompt(ui, "Choose a file or folder", "Full path", "", "OK", move |gui, ui, path| {
                    run(gui, ui, vec![PathBuf::from(path)]);
                });
            }
            _ => {}
        }
    }

    /// The open dialog of [`ask`](Self::ask) or [`prompt`](Self::prompt).
    pub fn dialogs(&mut self, ui: &mut Ui<'_>) {
        self.chosen(ui);
        if let Some(question) = &self.question
            && ui
                .alert_dialog(QUESTION, &question.title)
                .description(&question.text)
                .confirm(&question.confirm)
                .danger()
                .confirmed()
            && let Some(question) = self.question.take()
        {
            self.later(ui, question.run);
        }
        let Some(prompt) = &mut self.prompt else { return };
        let mut answered = false;
        ui.dialog(PROMPT).title(&prompt.title).children(|ui| {
            let typed = ui.field(&prompt.label).children(|ui| {
                ui.text_input(&mut prompt.value).aria_label(&prompt.label).autofocus().w_fill().submitted()
            });
            ui.row().w_fill().gap(8).justify_end().children(|ui| {
                if ui.button("Cancel").outline().clicked() {
                    ui.close_dialog(PROMPT);
                }
                let empty = prompt.value.trim().is_empty();
                let confirmed = ui.button(&prompt.confirm).primary().disabled(empty).clicked();
                answered = !empty && (confirmed || typed);
            });
        });
        if answered && let Some(prompt) = self.prompt.take() {
            ui.close_dialog(PROMPT);
            let value = prompt.value.trim().to_owned();
            self.later(ui, move |gui, ui| (prompt.run)(gui, ui, value));
        }
    }

    pub fn playlist_names(&self) -> Vec<String> {
        self.playlists.value.iter().flatten().map(|p| p.name.clone()).collect()
    }

    /// Choices for a combobox. Its fields do not shorten what they show.
    pub fn playlist_options(&self) -> Vec<(String, String)> {
        let short = |name: &str| match name.char_indices().nth(30) {
            Some((end, _)) => format!("{}…", &name[..end]),
            None => name.to_owned(),
        };
        self.playlist_names().into_iter().map(|name| (name.clone(), short(&name))).collect()
    }
}

/// How many tracks a command added, when it left some out.
fn counts(data: &Value) -> Option<String> {
    let report = data["actions"].get(0).or_else(|| data["results"].as_object()?.values().next())?;
    let (added, skipped) = (report["added"].as_u64()?, report["skipped"].as_u64()?);
    (skipped > 0).then(|| format!("{added} added, {skipped} left out because they are there already"))
}

/// Something read from musicctl.
pub struct Loaded<T> {
    pub value: Option<T>,
    pub error: Option<String>,
    pub warnings: Vec<String>,
    pub loading: bool,
    /// Number of the latest request; answers to earlier ones are dropped.
    request: u64,
    outdated: bool,
}

impl<T> Default for Loaded<T> {
    fn default() -> Self {
        Loaded { value: None, error: None, warnings: Vec::new(), loading: false, request: 0, outdated: false }
    }
}

impl<T> Loaded<T> {
    /// Whether it is to be read: for the first time, or [again](Self::reload).
    pub fn is_new(&self) -> bool {
        self.request == 0 || self.outdated
    }

    pub fn begin(&mut self) -> u64 {
        self.request += 1;
        self.loading = true;
        self.outdated = false;
        self.request
    }

    pub fn finish(&mut self, request: u64, answer: Answer<T>) {
        if request == self.request {
            let Answer { value, error, warnings } = answer;
            *self = Loaded { value, error, warnings, request, ..Loaded::default() };
        }
    }

    /// Has it read again, and keeps showing the old value until then.
    pub fn reload(&mut self) {
        self.outdated = true;
    }

    /// Empties it and drops an answer that is still to come.
    pub fn clear(&mut self) {
        *self = Loaded { request: self.request + 1, ..Loaded::default() };
    }
}

/// What a command returned: after a partial failure, data and an error.
pub struct Answer<T> {
    pub value: Option<T>,
    pub error: Option<String>,
    pub warnings: Vec<String>,
}

impl<T> From<Result<T, String>> for Answer<T> {
    fn from(result: Result<T, String>) -> Self {
        let (value, error) = match result {
            Ok(value) => (Some(value), None),
            Err(error) => (None, Some(error)),
        };
        Answer { value, error, warnings: Vec::new() }
    }
}

pub fn answer<T: DeserializeOwned>(result: Result<Envelope, String>) -> Answer<T> {
    let envelope = match result {
        Ok(envelope) => envelope,
        Err(error) => return Err(error).into(),
    };
    let nothing = envelope.data.is_null();
    // With data, a bare exit code says only that some of it is bad news.
    let error = match &envelope.error {
        Some(e) if nothing || !e.is_bare() => Some(envelope.message()),
        _ => None,
    };
    let warnings = if nothing && error.is_some() { Vec::new() } else { envelope.meta.warnings };
    match read(envelope.data) {
        _ if nothing && error.is_some() => Answer { value: None, error, warnings },
        Ok(value) => Answer { value: Some(value), error, warnings },
        Err(unreadable) => Answer { value: None, error: error.or(Some(unreadable)), warnings },
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn late_answers_are_dropped() {
        let mut slot = Loaded::default();
        let (first, second) = (slot.begin(), slot.begin());
        slot.finish(first, Ok(1).into());
        assert!(slot.loading && slot.value.is_none());
        slot.finish(second, Ok(2).into());
        assert_eq!(slot.value, Some(2));
        slot.clear();
        slot.finish(second, Ok(3).into());
        assert_eq!(slot.value, None);
    }

    #[test]
    fn partial_failures_keep_their_data() {
        let envelope = |data: &str, kind: &str, message: &str| {
            let text = format!(
                r#"{{"ok": false, "data": {data}, "error": {{"type": "{kind}", "message": "{message}",
                "exit_code": 1}}, "meta": {{"warnings": ["w"]}}}}"#
            );
            answer::<Vec<u8>>(Ok(serde_json::from_str(&text).unwrap()))
        };
        let findings = envelope("[1]", "ExitCode", "");
        assert_eq!((findings.value, findings.error), (Some(vec![1]), None));
        assert_eq!(findings.warnings, ["w"]);
        let partial = envelope("[1]", "SyncError", "half");
        assert_eq!((partial.value, partial.error), (Some(vec![1]), Some("half".into())));
        let failed = envelope("null", "ExitCode", "");
        assert_eq!((failed.value, failed.error), (None, Some("w".into())));
        assert!(failed.warnings.is_empty(), "shown once");
    }
}
