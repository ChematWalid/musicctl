//! What needs spotDL while it is missing waits here: spotDL is offered, and then all of it goes on by itself.

use cpui::Ui;
use serde::Deserialize;

use super::envelope::Envelope;
use super::jobs::{CANCELLED, Job, Jobs};
use super::loaded::answer;
use super::model::Model;
use super::problem::Action;
use super::shared::Shared;
use crate::args;

/// Id of the dialog.
pub const SPOTDL: &str = "spotdl";
/// The name of the job.
pub const INSTALL: &str = "Install spotDL";

/// What came of the offer.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Came {
    Installed,
    /// The user does not want it now.
    NotNow,
    /// musicctl cannot install it here.
    Impossible,
}

type GoOn = Box<dyn FnOnce(&mut Model, &mut Ui<'_>, Came) + Send>;

/// How it can be installed, as `musicctl setup --programs` tells it.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Offer {
    name: String,
    state: String,
    /// The commands, one after the other.
    pub steps: Vec<String>,
    /// What comes with it; may be empty.
    pub brings: String,
}

#[derive(Default, Deserialize)]
#[serde(default)]
struct Installed {
    problem: String,
}

#[derive(Default)]
pub struct Spotdl {
    /// What was asked for, by its name, and how it goes on.
    waiting: Vec<(String, GoOn)>,
    pub offer: Option<Offer>,
    /// Why it could not be installed.
    pub problem: String,
    installs: bool,
    /// The command that the user did not go on with: its form gets back what was typed.
    given_back: Option<Vec<String>>,
}

impl Spotdl {
    /// What was asked for first.
    pub fn asked_for(&self) -> Option<&str> {
        self.waiting.first().map(|(title, _)| title.as_str())
    }

    /// What follows `command` in the one that the user did not go on with, once.
    pub fn given_back(&mut self, command: &[String]) -> Option<Vec<String>> {
        let args = self.given_back.take_if(|args| args.starts_with(command))?;
        Some(args[command.len()..].to_vec())
    }

    /// Whether the user has to answer.
    pub fn asks(&self) -> bool {
        self.offer.is_some() && !self.installs
    }
}

/// Whether a command ended because spotDL is missing.
pub fn is_missing(result: &Result<Envelope, String>) -> bool {
    let needs = |action: &Action| *action == Action::InstallSpotdl;
    result.as_ref().is_ok_and(|it| {
        !it.ok && (it.error.as_ref().is_some_and(|e| needs(&e.action)) || it.meta.actions.iter().any(needs))
    })
}

impl Jobs {
    /// The job with this number was started by the GUI, not by the user.
    pub fn began_by_itself(&mut self, number: u64) {
        self.list.iter_mut().filter(|job| job.number == number).for_each(|job| job.by_itself = true);
    }
}

impl Shared {
    /// Runs a short command for what the user calls `title`; `then` gets its result, once spotDL is there if it
    /// needs that.
    pub fn ask_musicctl(
        &self,
        ui: &Ui<'_>,
        title: String,
        args: Vec<String>,
        then: impl FnOnce(&mut Model, &mut Ui<'_>, Result<Envelope, String>, Came) + Send + 'static,
    ) {
        let line = args.clone();
        self.call(
            ui,
            move |client| client.command(&line),
            move |model, ui, result| {
                if !is_missing(&result) {
                    then(model, ui, result, Came::Installed);
                    return;
                }
                let again = title.clone();
                model.wait_for_spotdl(ui, title, move |model, ui, came| match came {
                    Came::Installed => model.shared.ask_musicctl(ui, again, args, then),
                    _ => then(model, ui, result, came),
                });
            },
        );
    }
}

impl Model {
    /// Offers to install spotDL for what the user calls `title`, and then goes on.
    pub fn wait_for_spotdl(
        &mut self,
        ui: &mut Ui<'_>,
        title: String,
        go_on: impl FnOnce(&mut Model, &mut Ui<'_>, Came) + Send + 'static,
    ) {
        let spotdl = &mut self.shared.spotdl;
        spotdl.waiting.push((title, Box::new(go_on)));
        if spotdl.waiting.len() > 1 {
            return;
        }
        self.shared.call(
            ui,
            |client| answer::<Vec<Offer>>(client.command(&args!["setup", "--programs"])).value,
            |model, ui, offers| {
                let offer = offers.into_iter().flatten().find(|offer| offer.name == "spotdl");
                match offer.as_ref().map(|offer| offer.state.as_str()) {
                    Some("installed") => model.spotdl_came(ui, Came::Installed),
                    Some("needed" | "optional") => {
                        model.shared.spotdl.offer = offer;
                        ui.open_dialog(SPOTDL);
                    }
                    _ => model.spotdl_came(ui, Came::Impossible),
                }
            },
        );
    }

    /// Starts `job`, which ended with `result` without spotDL, again once that is there. It keeps its number, as
    /// others know it by that.
    pub(super) fn run_with_spotdl(&mut self, ui: &mut Ui<'_>, job: Job, result: Result<Envelope, String>) {
        self.wait_for_spotdl(ui, job.title.clone(), move |model, ui, came| {
            if came == Came::Installed {
                model.shared.launch(ui, job);
                return;
            }
            let Job { then: Some(then), args, .. } = job else { return };
            if came == Came::NotNow {
                model.shared.spotdl.given_back = Some(args);
                then(model, ui, Err(CANCELLED.into()));
            } else {
                then(model, ui, result);
            }
        });
    }

    /// The answer to the offer. All that waits goes on, or ends.
    pub fn spotdl_came(&mut self, ui: &mut Ui<'_>, came: Came) {
        for (_, go_on) in std::mem::take(&mut self.shared.spotdl).waiting {
            go_on(self, ui, came);
        }
    }

    /// Installs it with progress. When that fails, the offer is there again and says why.
    pub fn install_spotdl(&mut self, ui: &mut Ui<'_>) {
        self.shared.spotdl.installs = true;
        ui.close_dialog(SPOTDL);
        self.shared.start(ui, INSTALL, args!["setup", "--install", "spotdl"], |model, ui, result| {
            if result.is_err() {
                model.spotdl_came(ui, Came::NotNow);
                return;
            }
            let answer = answer::<Vec<Installed>>(result);
            let failed = answer.value.into_iter().flatten().map(|it| it.problem).find(|it| !it.is_empty());
            let Some(problem) = failed.or(answer.error.map(|error| error.text)) else {
                model.setup.now.reload();
                model.settings.accounts.status.reload();
                model.spotdl_came(ui, Came::Installed);
                return;
            };
            (model.shared.spotdl.problem, model.shared.spotdl.installs) = (problem, false);
            ui.open_dialog(SPOTDL);
        });
    }
}
