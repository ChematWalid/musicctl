//! Themes that come from files: one after the other, and one message for all of them.

use std::collections::VecDeque;
use std::path::{Path, PathBuf};

use cpui::Ui;
use serde::Deserialize;

use super::super::envelope::Envelope;
use super::super::message::message;
use super::super::model::Model;
use super::super::problem::Problem;
use super::super::shared::Undo;
use crate::args;
use crate::nav::Command;

/// What the error is called when another theme has the name.
const TAKEN: &str = "NameTakenError";

/// A theme that was imported.
#[derive(Default, Deserialize)]
#[serde(default)]
struct Came {
    theme: String,
    /// What musicctl does not know of it.
    left_out: Vec<String>,
}

#[derive(Default)]
pub struct Arriving {
    files: VecDeque<PathBuf>,
    running: bool,
    came: Vec<Came>,
    failed: Vec<Problem>,
}

impl Model {
    /// Takes the themes in `files` over, without turning one on.
    pub fn import_themes(&mut self, ui: &mut Ui<'_>, files: Vec<PathBuf>) {
        self.themes.arriving.files.extend(files);
        ui.request_repaint();
    }

    /// Goes on with the next file. A dialog may have what somebody types, and may ask for the name of the last one.
    pub(super) fn follow_arriving(&mut self, ui: &mut Ui<'_>) {
        if self.themes.arriving.running || self.shared.questions.in_front {
            return;
        }
        match self.themes.arriving.files.pop_front() {
            Some(file) => self.import_theme(ui, &file, None),
            None => self.tell_arrived(ui),
        }
    }

    /// Imports the theme in `file`. If there is one of that name, it asks for another `name`.
    fn import_theme(&mut self, ui: &Ui<'_>, file: &Path, name: Option<&str>) {
        let named = name.map(|name| format!("--name={name}"));
        let shown = file.display().to_string();
        let args: Vec<_> =
            [args!["theme", "import"], named.into_iter().collect(), args!["--", shown.as_str()]].concat();
        let (file, asks) = (file.to_owned(), name.is_none());
        self.themes.arriving.running = true;
        self.shared.hold();
        self.shared.changing.themes += 1;
        self.shared.call(
            ui,
            move |client| client.command(&args),
            move |model, ui, result| {
                model.shared.release();
                model.shared.changing.themes -= 1;
                model.themes.arriving.running = false;
                model.themes.list.reload();
                let is_taken = |e: &Envelope| e.error.as_ref().is_some_and(|why| why.kind == TAKEN);
                if asks && result.as_ref().is_ok_and(is_taken) {
                    model.ask_for_name(ui, file);
                    return;
                }
                let arriving = &mut model.themes.arriving;
                match result.map_err(Problem::from).and_then(Envelope::worked) {
                    Ok(envelope) => arriving.came.push(Came::deserialize(envelope.data).unwrap_or_default()),
                    Err(error) if asks => arriving.failed.push(error),
                    Err(error) => model.shared.error = Some(error),
                }
            },
        );
    }

    fn ask_for_name(&mut self, ui: &mut Ui<'_>, file: PathBuf) {
        let typed = file.file_stem().unwrap_or_default().to_string_lossy().into_owned();
        let title = "There is a theme of that name already";
        self.shared.prompt(ui, title, "Name for this one", typed, "Import", move |model, ui, name| {
            model.import_theme(ui, &file, Some(&name));
        });
    }

    /// Says once what became of all files.
    fn tell_arrived(&mut self, ui: &mut Ui<'_>) {
        let failed = std::mem::take(&mut self.themes.arriving.failed);
        match <[Problem; 1]>::try_from(failed) {
            Ok([only]) => self.shared.error = Some(only),
            Err(all) if !all.is_empty() => {
                let texts: Vec<_> = all.into_iter().map(|problem| problem.text).collect();
                self.shared.error = Some(texts.join("\n").into());
            }
            Err(_) => {}
        }
        let came = std::mem::take(&mut self.themes.arriving.came);
        let names: Vec<_> = came.iter().map(|it| it.theme.as_str()).collect();
        let (title, last) = match names.as_slice() {
            [] => return,
            [only] => (format!("Imported the theme {only}. It is not on yet."), None),
            [others @ .., last] => {
                let title = format!("Imported the themes {} and {last}. None is on yet.", others.join(", "));
                (title, Some(format!("Undo takes back only the last one, {last}.")))
            }
        };
        let left_out: Vec<_> = came.iter().flat_map(|it| it.left_out.clone()).collect();
        let left_out = (!left_out.is_empty())
            .then(|| format!("Left out, as musicctl does not know it: {}", left_out.join(", ")));
        let text: Vec<_> = last.into_iter().chain(left_out).collect();
        self.shared.undo = Some(Undo::Themes);
        message(ui, title).success().action("Undo", Command::Undo).key("edit").description(text.join("\n"));
    }
}
