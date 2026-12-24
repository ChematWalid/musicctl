//! Files of musicctl with choices of the user that are damaged: the user can go on without them.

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
    /// `which playlists you keep at the top`
    holds: String,
    /// What happens without it.
    lost: String,
}

impl Found {
    fn question(&self) -> String {
        let each = self.damaged.iter().map(|it| format!("musicctl cannot read {}. {}", it.holds, it.lost));
        each.chain(["What cannot be read is kept beside the new file.".into()]).collect::<Vec<_>>().join(" ")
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
                let title = "Go on without the damaged file?";
                model.shared.ask(ui, title, found.question(), "Go on without it", |model, ui| {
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
