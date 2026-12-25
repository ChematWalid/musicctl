//! What is done with themes. Every change can be undone.

use std::path::Path;

use cpui::{FileDialog, Ui};
use serde_json::Value;

use super::super::envelope::Envelope;
use super::super::message::message;
use super::super::model::Model;
use super::super::problem::Problem;
use super::super::shared::{Shared, Undo};
use super::{Draft, Focus, Theme};
use crate::args;
use crate::look::{Brightness, Look, OF_THEME};
use crate::nav::Command;

/// What the error is called when another theme has the name.
const TAKEN: &str = "NameTakenError";
const ENDING: &str = "toml";

fn way(keep: bool) -> &'static str {
    if keep { "--keep-colours" } else { "--correct-colours" }
}

/// Whether `file` can be a theme.
pub fn is_theme(file: &Path) -> bool {
    file.extension().is_some_and(|ending| ending.eq_ignore_ascii_case(ENDING))
}

impl Shared {
    /// Runs a command that changes the themes. `done` gets the name as musicctl saved it, `then` what it said if it worked.
    fn change_themes(
        &mut self,
        ui: &Ui<'_>,
        args: Vec<String>,
        done: impl FnOnce(&str) -> String + Send + 'static,
        next: &'static str,
        then: impl FnOnce(&mut Model, &mut Ui<'_>, Option<&Value>) + Send + 'static,
    ) {
        self.editing = true;
        self.call(
            ui,
            move |client| client.command(&args),
            move |model, ui, result| {
                model.shared.editing = false;
                model.themes.list.reload();
                model.shared.options.reload();
                let result = result.map_err(Problem::from).and_then(Envelope::worked);
                then(model, ui, result.as_ref().ok().map(|envelope| &envelope.data));
                match result {
                    Ok(envelope) => {
                        model.shared.undo = Some(Undo::Themes);
                        let text = done(envelope.data["theme"].as_str().unwrap_or_default());
                        message(ui, text).success().action(next, Command::Undo).key("edit");
                    }
                    Err(error) => model.shared.error = Some(error),
                }
            },
        );
    }

    /// Makes the themes what they were before the last change.
    pub fn undo_themes(&mut self, ui: &Ui<'_>) {
        let done = |_: &str| "The themes are as before".to_owned();
        self.change_themes(ui, args!["undo", "--theme"], done, "Redo", |_, _, _| {});
    }

    pub fn rename_theme(&mut self, ui: &mut Ui<'_>, name: String) {
        let title = format!("Rename the theme {name}");
        self.prompt(ui, title, "New name", name.clone(), "Rename", move |model, ui, new| {
            let args = args!["theme", "rename", "--", name.as_str(), new];
            let done = |name: &str| format!("The theme is called {name} now");
            model.shared.change_themes(ui, args, done, "Undo", |_, _, _| {});
        });
    }

    pub fn delete_theme(&mut self, ui: &Ui<'_>, name: &str) {
        let done = |name: &str| format!("Deleted the theme {name}");
        self.change_themes(ui, args!["theme", "delete", "--", name], done, "Undo", |_, _, _| {});
    }

    /// Lets the user choose where, and saves the theme there as a file for others.
    pub fn export_theme(&mut self, ui: &mut Ui<'_>, name: String) {
        let dialog = FileDialog::save_file().title("Export the theme").file_name(format!("{name}.{ENDING}"));
        self.choose(ui, dialog, move |model, ui, files| {
            let file = files[0].display().to_string();
            let args = args!["theme", "export", format!("--output={file}"), "--", name.as_str()];
            model.shared.act(ui, args, format!("Saved the theme to {file}"));
        });
    }

    pub fn choose_theme_file(&mut self, ui: &mut Ui<'_>) {
        let dialog = FileDialog::open_file().title("Import a theme");
        self.choose(ui, dialog, |model, ui, files| model.shared.import_theme(ui, &files[0], None));
    }

    /// Takes the theme in `file` over, without turning it on. If there is one of that name, it asks for another `name`.
    pub fn import_theme(&mut self, ui: &Ui<'_>, file: &Path, name: Option<&str>) {
        let named = name.map(|name| format!("--name={name}"));
        let shown = file.display().to_string();
        let args: Vec<_> =
            [args!["theme", "import"], named.into_iter().collect(), args!["--", shown.as_str()]].concat();
        let (file, asks) = (file.to_owned(), name.is_none());
        self.editing = true;
        self.call(
            ui,
            move |client| client.command(&args),
            move |model, ui, result| {
                model.shared.editing = false;
                model.themes.list.reload();
                let is_taken = |e: &Envelope| e.error.as_ref().is_some_and(|why| why.kind == TAKEN);
                if asks && result.as_ref().is_ok_and(is_taken) {
                    let typed = file.file_stem().unwrap_or_default().to_string_lossy().into_owned();
                    let title = "There is a theme of that name already";
                    model.shared.prompt(
                        ui,
                        title,
                        "Name for this one",
                        typed,
                        "Import",
                        move |model, ui, name| {
                            model.shared.import_theme(ui, &file, Some(&name));
                        },
                    );
                    return;
                }
                match result.map_err(Problem::from).and_then(Envelope::worked) {
                    Ok(envelope) => model.shared.imported(ui, &envelope.data),
                    Err(error) => model.shared.error = Some(error),
                }
            },
        );
    }

    fn imported(&mut self, ui: &mut Ui<'_>, data: &Value) {
        self.undo = Some(Undo::Themes);
        let name = data["theme"].as_str().unwrap_or_default();
        let toast = message(ui, format_args!("Imported the theme {name}. It is not on yet.")).success();
        let toast = toast.action("Undo", Command::Undo).key("edit");
        let left_out: Vec<_> =
            data["left_out"].as_array().into_iter().flatten().filter_map(Value::as_str).collect();
        if !left_out.is_empty() {
            toast
                .description(format_args!("Left out, as musicctl does not know it: {}", left_out.join(", ")));
        }
    }
}

impl Model {
    /// Turns `theme` on. It is worn at once, and musicctl hears of it then.
    pub fn use_theme(&mut self, ui: &Ui<'_>, theme: &Theme) {
        self.themes.editing = false;
        self.wear(theme.name.clone(), theme.worn());
        let args = args!["theme", "use", "--", theme.name.as_str()];
        self.shared.change_themes(ui, args, |name| format!("The theme is {name}"), "Undo", |_, _, _| {});
    }

    /// Goes back to the present look, whatever is on. A draft stays, but is not worn.
    pub fn use_present_look(&mut self, ui: &Ui<'_>) {
        let Look { theme: name, values, .. } = Look::default();
        self.use_theme(ui, &Theme { name, values, ..Theme::default() });
    }

    fn wear(&mut self, theme: String, values: crate::look::Values) {
        let look = &mut self.window.state.look;
        let (brightness, accent) = (look.brightness, look.accent.clone());
        *look = Look { theme, values, brightness, accent, ..Look::default() };
    }

    /// Turns `theme` on with that side, which every other theme has then too.
    pub fn use_side(&mut self, ui: &Ui<'_>, theme: &Theme, brightness: Brightness) {
        self.themes.editing = false;
        self.wear(theme.name.clone(), theme.worn());
        self.window.state.look.brightness = brightness;
        let args =
            args!["theme", "use", format!("--brightness={}", brightness.word()), "--", theme.name.as_str()];
        self.shared.change_themes(ui, args, |name| format!("The theme is {name}"), "Undo", |_, _, _| {});
    }

    /// Draws the colours of the theme that is on as they are, or with `keep` off corrects what is hard to see.
    pub fn keep_colours(&mut self, ui: &Ui<'_>, keep: bool) {
        let name = self.window.state.look.theme.clone();
        let args = args!["theme", "use", way(keep), "--", name];
        let done = move |name: &str| match keep {
            true => format!("{name} keeps its colours"),
            false => format!("What is hard to see in {name} is corrected"),
        };
        self.shared.change_themes(ui, args, done, "Undo", |_, _, _| {});
    }

    /// Opens the editor with a copy of `theme`, or with `own` with that theme. Asks before it forgets another draft.
    pub fn edit_theme(&mut self, ui: &mut Ui<'_>, theme: &Theme, own: bool) {
        let theme = theme.clone();
        let begin = move |model: &mut Model| {
            if let Some(list) = &model.themes.list.value {
                model.window.state.theme_draft = Some(Draft::of(&theme, list, own));
                model.themes.side = None;
                model.go_on();
            }
        };
        if self.window.state.theme_draft.as_ref().is_some_and(Draft::is_changed) {
            self.ask_to_forget(ui, "You can work on one theme at a time.", begin);
        } else {
            self.shared.later(ui, move |model, _| begin(model));
        }
    }

    fn ask_to_forget(&mut self, ui: &mut Ui<'_>, why: &str, then: impl FnOnce(&mut Model) + Send + 'static) {
        let Some(draft) = &self.window.state.theme_draft else { return };
        let title = format!("Throw away your theme “{}”?", draft.name);
        let text = format!("It is not saved, and this cannot be undone. {why}");
        self.shared.ask(ui, title, text.trim_end(), "Throw it away", move |model, _| then(model));
    }

    /// Shows the editor with the draft.
    pub fn go_on(&mut self) {
        (self.themes.editing, self.themes.focus) = (true, Some(Focus::Editor));
    }

    /// The GUI is in the theme from before again. What was changed stays as a draft.
    pub fn close_editor(&mut self) {
        let Some(draft) = &self.window.state.theme_draft else { return };
        let theme = draft.base.clone();
        if !draft.is_changed() {
            self.window.state.theme_draft = None;
        }
        (self.themes.editing, self.themes.focus) = (false, Some(Focus::Card(theme)));
    }

    /// Forgets the draft, after a question.
    pub fn discard_draft(&mut self, ui: &mut Ui<'_>) {
        self.ask_to_forget(ui, "", |model| model.window.state.theme_draft = None);
    }

    /// Saves the draft and turns it on: under its name as a new theme if it is no change of one.
    pub fn save_draft(&mut self, ui: &Ui<'_>) {
        let Some(draft) = self.window.state.theme_draft.clone() else { return };
        let (from, name) = if draft.own {
            (format!("--was={}", draft.stamp), draft.base.clone())
        } else {
            (format!("--from={}", draft.base), draft.name.clone())
        };
        let args = [
            args!["theme", "save", "--use", way(draft.keep), from],
            draft.options(),
            args!["--", name.as_str()],
        ]
        .concat();
        let done = |name: &str| format!("Saved the theme {name}");
        let worn = draft.look(None, OF_THEME, self.themes.checked.of(&draft, false)).values;
        let frees_accent = draft.has_new_accent() && self.window.state.look.accent != OF_THEME;
        self.shared.change_themes(ui, args, done, "Undo", move |model, ui, data| {
            let Some(data) = data else { return };
            let name = data["theme"].as_str().unwrap_or(&name).to_owned();
            model.after_saving(draft, &name, data["stamp"].as_str().unwrap_or_default());
            model.wear(name, worn);
            if frees_accent {
                model.free_accent(ui);
            }
        });
    }

    /// Closes the editor, unless something was changed since `sent` went to musicctl.
    fn after_saving(&mut self, sent: Draft, name: &str, stamp: &str) {
        let Some(draft) = &mut self.window.state.theme_draft else { return };
        if !draft.is_like(&sent) {
            draft.follow_saved(sent, name, stamp);
            return;
        }
        self.window.state.theme_draft = None;
        if self.themes.editing {
            (self.themes.editing, self.themes.focus) = (false, Some(Focus::Card(name.to_owned())));
        }
    }

    /// The accent is that of the theme again, which has a new one.
    fn free_accent(&mut self, ui: &Ui<'_>) {
        self.window.state.look.accent = OF_THEME.into();
        let args = args!["config", "set", "--", "gui.accent", OF_THEME];
        self.shared.call(
            ui,
            move |client| client.command(&args),
            |model, _, result| {
                model.shared.error = result.map_err(Problem::from).and_then(Envelope::worked).err();
                model.config_changed();
            },
        );
    }
}
