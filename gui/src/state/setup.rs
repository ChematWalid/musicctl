//! The setup and the folders of the library, as `tarab setup` and `tarab library` tell them.

use cpui::Ui;
use serde::Deserialize;

use super::job_report::report;
use super::loaded::{Answer, Loaded, answer};
use super::message::message;
use super::model::Model;
use super::shared::Shared;
use super::taste::{Liking, Taste};
use super::trash::Trash;
use super::wanted::Wanted;
use crate::args;
use crate::nav::Page;
use crate::platform::browser;

/// A folder of the library.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Place {
    pub path: String,
    pub exists: bool,
    /// Songs or playlists in it.
    pub items: usize,
    pub size: u64,
    pub free: u64,
    /// Why it cannot be used, such as a disk that is missing.
    pub problem: String,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Folders {
    pub songs: Place,
    pub playlists: Place,
    pub trash: Trash,
    /// A move that broke off.
    pub unfinished_move: Option<Unfinished>,
}

#[derive(Clone, Debug, Deserialize)]
pub struct Unfinished {
    pub folder: String,
    /// The new place is used already: only old files are left to delete.
    pub in_use: bool,
}

/// Songs that are not in the library.
#[derive(Clone, Debug, Default, PartialEq, Deserialize)]
#[serde(default)]
pub struct Look {
    pub folder: String,
    pub songs: usize,
    pub size: u64,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Added {
    pub added: usize,
    pub doubles: Vec<String>,
    pub failed: Vec<String>,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Suggested {
    pub folder: String,
    pub free: u64,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Program {
    pub name: String,
    /// How its makers write it.
    pub title: String,
    pub found: bool,
    /// Follows "for".
    pub purpose: String,
    /// The commands for this computer, one after the other.
    pub steps: Vec<String>,
    /// Whether Tarab can carry them out itself.
    pub installs: bool,
    /// The command that updates it: empty when that is not known, `None` when it need not be offered.
    pub update: Option<String>,
    pub page: String,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Choice {
    pub name: String,
    pub question: String,
    pub sends: String,
    /// `None`: never decided.
    pub on: Option<bool>,
    pub problem: String,
}

/// Everything that the guide shows.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Found {
    /// Nobody has chosen a folder yet, and there are no songs.
    pub needed: bool,
    pub library: Folders,
    pub suggested: Suggested,
    pub found: Vec<Look>,
    pub programs: Vec<Program>,
    pub choices: Vec<Choice>,
    pub looked: Option<Look>,
    pub taste: Taste,
    /// Those that YouTube Music has for a name, when it was asked.
    pub found_artists: Option<Vec<String>>,
}

/// What happens to the files of songs that are added.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum How {
    #[default]
    Copy,
    Move,
    Link,
}

/// Songs from a folder, on their way into the library.
#[derive(Default)]
pub struct Adding {
    pub looked: Option<Look>,
    pub how: How,
    pub added: Option<Added>,
}

#[derive(Default)]
pub struct Setup {
    pub now: Loaded<Found>,
    pub folders: Loaded<Folders>,
    pub adding: Adding,
    pub liking: Liking,
    /// The user does without the guide. The window remembers it.
    pub without_guide: bool,
    /// The open page of the guide.
    pub step: usize,
    /// What was to play when a program was missing.
    pub wanted: Option<Wanted>,
    /// The programs with which the music that is to play began again.
    pub tried: Vec<String>,
    /// Another window had the keyboard, such as the terminal in which programs are installed.
    pub(super) away: bool,
}

/// The names of the jobs.
pub const SETUP: &str = "Set up the library";
pub const LOOK: &str = "Look for songs";
pub const ADD: &str = "Add songs to the library";

impl Found {
    /// The library is there, or the user does without the guide to it.
    pub fn is_there(&self, without_guide: bool) -> bool {
        self.library.songs.problem.is_empty() && (!self.needed || without_guide)
    }
}

impl Setup {
    /// Whether Home leads to the guide, as there is no library and nobody does without it.
    pub fn is_needed(&self) -> bool {
        !self.without_guide && self.now.value.as_ref().is_some_and(|found| found.needed)
    }

    /// Reads what the guide shows when it is not there. For every frame that shows it.
    pub fn read(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if self.now.is_new() && !self.now.loading {
            shared.read(ui, &mut self.now, |model| &mut model.setup.now, args!["setup"]);
        }
    }

    /// Has the programs looked for again when the user comes back. For every frame that shows them.
    pub fn follow_programs(&mut self, ui: &Ui<'_>) {
        let away = !ui.window_focused();
        if std::mem::replace(&mut self.away, away) && !away {
            self.now.reload();
        }
    }

    /// The same for the folders.
    pub fn read_folders(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if self.folders.is_new() && !self.folders.loading {
            shared.read(ui, &mut self.folders, |model| &mut model.setup.folders, args!["library", "show"]);
        }
    }

    pub fn reload(&mut self) {
        self.now.reload();
        self.folders.reload();
    }
}

impl Model {
    /// The library is another one, or has other songs or another config file, by whoever.
    pub fn library_is_another(&mut self) {
        self.config_changed();
        self.library_changed();
    }

    /// Opens the page about the other programs, and looks for them again.
    pub fn show_programs(&mut self) {
        self.setup.now.reload();
        self.page = Page::Programs;
    }

    /// Gives `options` to the setup, which then tells how everything is.
    ///
    /// What was refused changes nothing: the rest stays shown.
    pub fn set_up(&mut self, ui: &Ui<'_>, options: &[String]) {
        let request = self.setup.now.begin();
        let args = [&args!["setup"], options].concat();
        self.shared.start(ui, SETUP, args, move |model, _, result| {
            let slot = &mut model.setup.now;
            let given = answer::<Found>(result);
            let value = given.value.or_else(|| slot.value.clone());
            slot.finish(request, Answer { value, ..given });
            model.library_is_another();
        });
    }

    /// Looks for the programs again, and says what came of it.
    pub fn check_programs(&mut self, ui: &Ui<'_>) {
        let request = self.setup.now.begin();
        self.shared.call(
            ui,
            |client| answer::<Found>(client.command(&args!["setup"])),
            move |model, ui, found| {
                if let Some(found) = &found.value {
                    let missing = found.programs.iter().filter(|program| !program.found);
                    let missing: Vec<_> = missing.map(|program| program.title.as_str()).collect();
                    let said = match missing.as_slice() {
                        [] => message(ui, "All programs are here").success(),
                        _ => message(ui, format_args!("Still missing: {}", missing.join(", "))).warning(),
                    };
                    said.key("programs");
                }
                model.setup.now.finish(request, found);
            },
        );
    }

    /// Counts the songs in `folder` and those inside it.
    pub fn look_for_songs(&mut self, ui: &Ui<'_>, folder: &str) {
        let args = args!["setup", format!("--look={folder}")];
        self.shared.start(ui, LOOK, args, |model, ui, result| {
            match answer::<Found>(result.clone()).value.and_then(|found| found.looked) {
                Some(looked) => (model.setup.adding.looked, model.setup.adding.added) = (Some(looked), None),
                None => report(model, ui, LOOK, result),
            }
        });
    }

    /// Adds the songs that were looked at. The library is read again after one that was cancelled, too.
    pub fn add_looked(&mut self, ui: &Ui<'_>) {
        let Adding { looked: Some(looked), how, .. } = &self.setup.adding else { return };
        let how = match how {
            How::Copy => "--copy",
            How::Move => "--move",
            How::Link => "--link",
        };
        let args = args!["library", "add", how, "--", looked.folder.as_str()];
        self.shared.start(ui, ADD, args, |model, ui, result| {
            match answer::<Added>(result.clone()).value {
                Some(added) => (model.setup.adding.added, model.setup.adding.looked) = (Some(added), None),
                None => report(model, ui, ADD, result),
            }
            model.library_is_another();
        });
    }

    /// Uses the library that is in `folder`; nothing is moved.
    pub fn use_library(&mut self, ui: &Ui<'_>, folder: &str) {
        let title = format!("Use the library in {folder}");
        let args = args!["library", "use", "--", folder];
        self.shared.start(ui, title.clone(), args, move |model, ui, result| {
            if result.as_ref().is_ok_and(|it| it.ok) {
                message(ui, "This is your library now").success();
            } else {
                report(model, ui, &title, result);
            }
            model.library_is_another();
        });
    }
}

impl Shared {
    /// Shows `folder` in the file manager.
    pub fn open_folder(&self, ui: &Ui<'_>, folder: String) {
        let shown = folder.clone();
        self.call(
            ui,
            move |_| browser::open(&folder),
            move |model, _, opened| {
                if !opened.unwrap_or(false) {
                    model.shared.error = Some(format!("The folder could not be opened: {shown}").into());
                }
            },
        );
    }
}
