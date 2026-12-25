//! Commands that take long: their progress, log and result.

mod ends;

use cpui::Ui;
use serde_json::Value;

use super::activity::RunState;
use super::client::{JobId, Started};
use super::envelope::Envelope;
use super::loaded::Answer;
use super::missing::Missing;
use super::model::Model;
use super::shared::Shared;
use crate::text::now;

/// Jobs kept in the list after they ended.
const KEEP: usize = 30;
/// The last lines kept of what each of them says.
const LINES: usize = 1000;
pub(super) const CANCELLED: &str = "Cancelled.";

type Done = Box<dyn FnOnce(&mut Model, &mut Ui<'_>, Result<Envelope, String>) + Send>;

#[derive(Default)]
pub struct Jobs {
    /// Newest first.
    pub(super) list: Vec<Job>,
    started: u64,
    /// Those up to this one may end with the GUI.
    given_up: u64,
    /// Results that came before the server said which job they belong to.
    early: Vec<(JobId, Envelope)>,
}

pub struct Job {
    pub number: u64,
    /// `None` until the server has accepted it.
    id: Option<JobId>,
    pub title: String,
    pub(super) args: Vec<String>,
    /// Seconds since 1970.
    pub started: f64,
    pub ended: Option<f64>,
    /// The log's id of this run.
    pub entry: Option<String>,
    pub done: f64,
    pub total: f64,
    pub message: String,
    pub log: Vec<String>,
    pub cancelled: bool,
    pub result: Option<Answer<Value>>,
    /// Songs that it could not download; its `result` does not repeat them.
    pub missing: Option<Missing>,
    pub(super) then: Option<Done>,
    /// Nobody asked for it, so nobody is asked anything.
    pub(super) by_itself: bool,
    /// The programs with which it began again.
    pub(super) tried: Vec<String>,
}

impl Job {
    fn new(number: u64, title: String, args: Vec<String>, then: Done) -> Job {
        Job {
            number,
            id: None,
            title,
            args,
            started: now(),
            ended: None,
            entry: None,
            done: 0.0,
            total: 0.0,
            message: String::new(),
            log: Vec::new(),
            cancelled: false,
            result: None,
            missing: None,
            then: Some(then),
            by_itself: false,
            tried: Vec::new(),
        }
    }

    /// From 0 to 1, when the command counts its steps.
    pub fn fraction(&self) -> Option<f64> {
        (self.total > 0.0).then_some(self.done / self.total)
    }

    /// Whether it did all that it was asked for.
    pub fn went_well(&self) -> bool {
        self.state() == RunState::Done
            && self.missing.is_none()
            && self.result.as_ref().is_some_and(|it| it.error.is_none())
    }

    pub fn state(&self) -> RunState {
        match &self.result {
            None => RunState::Running,
            Some(_) if self.cancelled => RunState::Cancelled,
            Some(Answer { value: None, error: Some(error), .. }) if !error.is_hint => RunState::Failed,
            Some(_) => RunState::Done,
        }
    }

    /// Whether it can be cancelled now, or as soon as the server has accepted it.
    pub fn can_cancel(&self) -> bool {
        !self.cancelled && self.result.is_none()
    }
}

impl Jobs {
    /// Newest first.
    pub fn all(&self) -> &[Job] {
        &self.list
    }

    /// Whether a job of this title runs.
    pub fn runs(&self, title: &str) -> bool {
        self.list.iter().any(|job| job.result.is_none() && job.title == title)
    }

    /// The job with this number, if it is still in the list.
    pub fn get(&self, number: u64) -> Option<&Job> {
        self.list.iter().find(|job| job.number == number)
    }

    pub fn is_running(&self, number: u64) -> bool {
        self.get(number).is_some_and(|job| job.result.is_none())
    }

    pub fn running(&self) -> usize {
        self.list.iter().filter(|job| job.result.is_none()).count()
    }

    /// Those that run, unless they may end.
    pub fn at_stake(&self) -> impl Iterator<Item = &Job> {
        self.list.iter().filter(|job| job.result.is_none() && job.number > self.given_up)
    }

    /// All that run now may end with the GUI.
    pub fn give_up(&mut self) {
        self.given_up = self.started;
    }

    fn find(&mut self, id: &JobId) -> Option<&mut Job> {
        self.list.iter_mut().find(|job| job.id.as_ref() == Some(id))
    }

    pub fn progress(&mut self, id: &JobId, done: Option<f64>, total: Option<f64>, message: String) {
        if let Some(job) = self.find(id) {
            (job.done, job.total, job.message) =
                (done.unwrap_or_default(), total.unwrap_or_default(), message);
        }
    }

    pub fn log(&mut self, id: &JobId, message: String) {
        if let Some(job) = self.find(id) {
            job.log.push(message);
            let old = job.log.len().saturating_sub(LINES);
            job.log.drain(..old);
        }
    }
}

impl Shared {
    /// See [`Client::ends_with_window`](super::client::Client::ends_with_window).
    pub fn server_ends_too(&self) -> bool {
        self.client.ends_with_window()
    }

    /// Runs a command that takes long; `then` gets its result. Returns the number of the job.
    ///
    /// Jobs that still run always stay in the list.
    pub fn start(
        &mut self,
        ui: &Ui<'_>,
        title: impl Into<String>,
        args: Vec<String>,
        then: impl FnOnce(&mut Model, &mut Ui<'_>, Result<Envelope, String>) + Send + 'static,
    ) -> u64 {
        self.jobs.started += 1;
        let number = self.jobs.started;
        self.launch(ui, Job::new(number, title.into(), args, Box::new(then)));
        number
    }

    pub(super) fn launch(&mut self, ui: &Ui<'_>, job: Job) {
        let (number, args, title) = (job.number, job.args.clone(), job.title.clone());
        self.jobs.list.retain(|old| old.number != number);
        self.jobs.list.insert(0, job);
        let mut ended = 0;
        self.jobs.list.retain(|job| {
            ended += usize::from(job.result.is_some());
            job.result.is_none() || ended <= KEEP
        });
        self.call(
            ui,
            move |client| client.start(&args, &title),
            move |model, ui, started| {
                let jobs = &mut model.shared.jobs;
                let Some(job) = jobs.list.iter_mut().find(|job| job.number == number) else { return };
                match started {
                    Ok(Started { job: id, entry }) => {
                        (job.id, job.entry) = (Some(id.clone()), Some(entry));
                        let unwanted = job.cancelled;
                        if let Some(i) = jobs.early.iter().position(|(early, _)| *early == id) {
                            let (_, envelope) = jobs.early.swap_remove(i);
                            model.finish(ui, &id, Ok(envelope));
                        } else if unwanted {
                            model.shared.cancel(ui, number);
                        }
                    }
                    Err(error) => model.end(ui, number, Err(error)),
                }
                if model.shared.jobs.list.iter().all(|job| job.id.is_some() || job.result.is_some()) {
                    model.shared.jobs.early.clear();
                }
            },
        );
    }

    /// Starts a job whose result is only told, not shown on a screen.
    pub fn run(&mut self, ui: &Ui<'_>, title: impl Into<String>, args: Vec<String>) {
        self.start_and_tell(ui, title.into(), args);
    }

    /// The same, and returns its number.
    pub(super) fn start_and_tell(&mut self, ui: &Ui<'_>, title: String, args: Vec<String>) -> u64 {
        let (name, told) = (title.clone(), args.clone());
        self.start(ui, title, args, move |model, ui, result| model.tell(ui, &name, &told, result))
    }

    pub fn cancel(&mut self, ui: &Ui<'_>, number: u64) {
        let Some(job) = self.jobs.list.iter_mut().find(|job| job.number == number) else { return };
        job.cancelled = true;
        let Some(id) = job.id.clone() else { return };
        self.call(
            ui,
            move |client| client.cancel(&id),
            move |model, _, result| {
                if let Err(error) = result {
                    let shared = &mut model.shared;
                    shared.jobs.list.iter_mut().filter(|job| job.number == number).for_each(|job| {
                        job.cancelled &= job.result.is_some();
                    });
                    shared.error = Some(error.into());
                }
            },
        );
    }
}
