//! What cannot go on yet waits here. A program that it lacks is offered, and then it goes on by itself.

use cpui::Ui;
use serde::Deserialize;

use super::envelope::Envelope;
use super::jobs::{CANCELLED, Job, Jobs};
use super::loaded::answer;
use super::model::Model;
use super::shared::Shared;
use crate::args;

/// Id of the dialog.
pub const PROGRAM: &str = "program";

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

/// How a program can be installed, as `musicctl setup --programs` tells it.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Offer {
    name: String,
    /// How its makers write it.
    pub title: String,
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

struct Held {
    program: String,
    /// What was asked for, by its name.
    title: String,
    go_on: GoOn,
}

#[derive(Default)]
pub struct Waiting {
    list: Vec<Held>,
    pub offer: Option<Offer>,
    /// Why it could not be installed.
    pub problem: String,
    installs: bool,
    /// The command that the user did not go on with: its form gets back what was typed.
    given_back: Option<Vec<String>>,
}

impl Waiting {
    /// What was asked for first.
    pub fn asked_for(&self) -> Option<&str> {
        self.list.first().map(|held| held.title.as_str())
    }

    /// Whether what the user calls `title` goes on once its program is there.
    pub fn holds(&self, title: &str) -> bool {
        self.list.iter().any(|held| held.title == title)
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

impl Jobs {
    /// The job with this number was started by the GUI, not by the user.
    pub fn began_by_itself(&mut self, number: u64) {
        self.list.iter_mut().filter(|job| job.number == number).for_each(|job| job.by_itself = true);
    }
}

impl Shared {
    /// Whether the job with this `number` runs, or will again when the program that it lacks is there.
    pub fn goes_on(&self, number: u64) -> bool {
        let unfinished = |job: &Job| job.result.is_none() || self.waiting.holds(&job.title);
        self.jobs.get(number).is_some_and(unfinished)
    }

    /// Runs a short command for what the user calls `title`; `then` gets its result, once the program that it
    /// needs is there.
    pub fn ask_musicctl(
        &self,
        ui: &Ui<'_>,
        title: String,
        args: Vec<String>,
        then: impl FnOnce(&mut Model, &mut Ui<'_>, Result<Envelope, String>, Came) + Send + 'static,
    ) {
        self.ask_with(ui, title, args, Vec::new(), then);
    }

    fn ask_with(
        &self,
        ui: &Ui<'_>,
        title: String,
        args: Vec<String>,
        tried: Vec<String>,
        then: impl FnOnce(&mut Model, &mut Ui<'_>, Result<Envelope, String>, Came) + Send + 'static,
    ) {
        let line = args.clone();
        self.call(
            ui,
            move |client| client.command(&line),
            move |model, ui, result| {
                let Some(program) = missing_program(&result) else {
                    then(model, ui, result, Came::Installed);
                    return;
                };
                let again = title.clone();
                model.wait_for_program(ui, program, title, tried, move |model, ui, came, tried| match came {
                    Came::Installed => model.shared.ask_with(ui, again, args, tried, then),
                    _ => then(model, ui, result, came),
                });
            },
        );
    }
}

/// The program that a command lacked, which can run again as it is when that is there.
pub fn missing_program(result: &Result<Envelope, String>) -> Option<String> {
    result.as_ref().ok()?.missing_program()
}

impl Model {
    /// Offers to install `program` for what the user calls `title`, and then goes on.
    ///
    /// `tried` are the programs with which it went on already, and `go_on` gets them for the next time. With the
    /// same one it does not go on again: that is there, and still the command cannot use it.
    pub fn wait_for_program(
        &mut self,
        ui: &mut Ui<'_>,
        program: String,
        title: String,
        mut tried: Vec<String>,
        go_on: impl FnOnce(&mut Model, &mut Ui<'_>, Came, Vec<String>) + Send + 'static,
    ) {
        if tried.contains(&program) {
            go_on(self, ui, Came::Impossible, tried);
            return;
        }
        tried.push(program.clone());
        let go_on: GoOn = Box::new(move |model, ui, came| go_on(model, ui, came, tried));
        let waiting = &mut self.shared.waiting;
        waiting.list.push(Held { program, title, go_on });
        if waiting.list.len() == 1 {
            self.offer_program(ui);
        }
    }

    /// Asks about the program that the first one needs.
    fn offer_program(&mut self, ui: &mut Ui<'_>) {
        let Some(program) = self.shared.waiting.list.first().map(|held| held.program.clone()) else { return };
        self.shared.call(
            ui,
            |client| answer::<Vec<Offer>>(client.command(&args!["setup", "--programs"])).value,
            move |model, ui, offers| {
                let offer = offers.into_iter().flatten().find(|offer| offer.name == program);
                match offer.as_ref().map(|offer| offer.state.as_str()) {
                    Some("installed") => model.program_came(ui, Came::Installed),
                    Some("needed") => {
                        model.shared.waiting.offer = offer;
                        ui.open_dialog(PROGRAM);
                    }
                    _ => model.program_came(ui, Came::Impossible),
                }
            },
        );
    }

    /// Starts `job`, which ended with `result` without `program`, again once that is there. It keeps its
    /// number, as others know it by that.
    pub(super) fn run_with_program(
        &mut self,
        ui: &mut Ui<'_>,
        program: String,
        mut job: Job,
        result: Result<Envelope, String>,
    ) {
        let tried = std::mem::take(&mut job.tried);
        self.wait_for_program(ui, program, job.title.clone(), tried, move |model, ui, came, tried| {
            if came == Came::Installed {
                job.tried = tried;
                model.shared.launch(ui, job);
                return;
            }
            let Job { then: Some(then), args, .. } = job else { return };
            let did_nothing = result.as_ref().is_ok_and(|envelope| envelope.data.is_null());
            if came == Came::NotNow && did_nothing {
                model.shared.waiting.given_back = Some(args);
                then(model, ui, Err(CANCELLED.into()));
            } else {
                then(model, ui, result);
            }
        });
    }

    /// The answer to the offer. All that waits for this program goes on, or ends.
    pub fn program_came(&mut self, ui: &mut Ui<'_>, came: Came) {
        let list = std::mem::take(&mut self.shared.waiting).list;
        let Some(program) = list.first().map(|held| held.program.clone()) else { return };
        let (these, others): (Vec<_>, Vec<_>) = list.into_iter().partition(|held| held.program == program);
        self.shared.waiting.list = others;
        self.offer_program(ui);
        for held in these {
            (held.go_on)(self, ui, came);
        }
    }

    /// Installs it with progress. When that fails, the offer is there again and says why.
    pub fn install_program(&mut self, ui: &mut Ui<'_>) {
        let waiting = &mut self.shared.waiting;
        let Some(offer) = &waiting.offer else { return };
        waiting.installs = true;
        let (title, args) =
            (format!("Install {}", offer.title), args!["setup", "--install", offer.name.clone()]);
        ui.close_dialog(PROGRAM);
        self.shared.start(ui, title, args, |model, ui, result| {
            if result.is_err() {
                model.program_came(ui, Came::NotNow);
                return;
            }
            let answer = answer::<Vec<Installed>>(result);
            let failed = answer.value.into_iter().flatten().map(|it| it.problem).find(|it| !it.is_empty());
            let Some(problem) = failed.or(answer.error.map(|error| error.text)) else {
                model.setup.now.reload();
                model.settings.accounts.status.reload();
                model.program_came(ui, Came::Installed);
                return;
            };
            (model.shared.waiting.problem, model.shared.waiting.installs) = (problem, false);
            ui.open_dialog(PROGRAM);
        });
    }
}
