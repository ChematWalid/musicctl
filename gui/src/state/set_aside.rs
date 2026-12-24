//! Files of musicctl with choices of the user that are damaged: the user can go on without them.

use std::path::PathBuf;

use cpui::Ui;
use serde::Deserialize;

use super::client::Client;
use super::problem::Problem;
use super::shared::Shared;
use crate::args;

#[derive(Deserialize)]
struct Found {
    damaged: Vec<Damaged>,
}

#[derive(Deserialize)]
struct Damaged {
    path: PathBuf,
    /// `which playlists you keep at the top`
    holds: String,
    /// What happens without it.
    lost: String,
}

impl Found {
    fn title(&self) -> &'static str {
        match self.damaged.len() {
            1 => "Go on without the damaged file?",
            _ => "Go on without the damaged files?",
        }
    }

    fn question(&self) -> String {
        let each = self.damaged.iter().map(Damaged::told);
        each.chain(["What cannot be read is kept beside the new file.".into()])
            .collect::<Vec<_>>()
            .join("\n\n")
    }
}

impl Damaged {
    fn told(&self) -> String {
        let name = self.path.file_name().unwrap_or_default().to_string_lossy();
        format!("musicctl cannot read {} ({name}). {}", self.holds, self.lost)
    }
}

fn look(client: &dyn Client) -> Result<Found, Problem> {
    client.command(&args!["--dry-run", "doctor", "--set-aside"])?.data_or_problem()
}

impl Shared {
    /// Finds out what is lost, asks, and sets the files aside.
    pub fn ask_to_set_aside(&self, ui: &Ui<'_>) {
        self.call(ui, look, |model, ui, found| match found {
            Ok(found) if found.damaged.is_empty() => model.library_changed(),
            Ok(found) => {
                model.shared.ask(ui, found.title(), found.question(), "Go on without it", |model, ui| {
                    let args = args!["doctor", "--set-aside"];
                    model.shared.act_then(ui, args, "musicctl goes on without it", |model, _| {
                        model.library_changed();
                    });
                });
            }
            Err(why) => model.shared.error = Some(why),
        });
    }
}
