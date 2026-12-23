//! Commands that take long: their progress, log and result.

use cpui::Ui;
use serde_json::Value;

use super::activity::{RunState, command_line};
use super::client::JobId;
use super::envelope::Envelope;
use super::loaded::{Answer, answer};
use super::message::message;
use super::model::Model;
use super::shared::Shared;
use crate::nav::{Command, Page};
use crate::text::now;

/// Jobs kept in the list after they ended.
const KEEP: usize = 30;
pub(super) const CANCELLED: &str = "Cancelled.";

type Done = Box<dyn FnOnce(&mut Model, &mut Ui<'_>, Result<Envelope, String>) + Send>;

#[derive(Default)]
pub struct Jobs {
    /// Newest first.
    pub(super) list: Vec<Job>,
    started: u64,
    /// Results that came before the server said which job they belong to.
    early: Vec<(JobId, Envelope)>,
}

pub struct Job {
    pub number: u64,
    /// `None` until the server has accepted it.
    id: Option<JobId>,
    pub title: String,
    /// As the log of what ran has it.
    pub(super) command: String,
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
    then: Option<Done>,
}

impl Job {
    fn new(number: u64, title: String, args: &[String], then: Done) -> Job {
        Job {
            number,
            id: None,
            title,
            command: command_line(args),
            started: now(),
            ended: None,
            entry: None,
            done: 0.0,
            total: 0.0,
            message: String::new(),
            log: Vec::new(),
            cancelled: false,
            result: None,
            then: Some(then),
        }
    }

    /// From 0 to 1, when the command counts its steps.
    pub fn fraction(&self) -> Option<f64> {
        (self.total > 0.0).then(|| self.done / self.total)
    }

    /// How far it is, in words. Downloads count to 100: the same as a percentage.
    pub fn count(&self) -> String {
        match self.total {
            100.0 => format!("{} %", self.done),
            total if total > 0.0 => format!("{} of {total}", self.done),
            _ => String::new(),
        }
    }

    pub fn state(&self) -> RunState {
        match &self.result {
            None => RunState::Running,
            Some(_) if self.cancelled => RunState::Cancelled,
            Some(Answer { value: None, error: Some(_), .. }) => RunState::Failed,
            Some(_) => RunState::Done,
        }
    }

    /// Whether it can be cancelled now.
    pub fn can_cancel(&self) -> bool {
        !self.cancelled && self.id.is_some()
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

    /// The one that started first of those that run, and how many more there are.
    pub fn first_running(&self) -> Option<(&Job, usize)> {
        let mut running = self.list.iter().rev().filter(|job| job.result.is_none());
        running.next().map(|first| (first, running.count()))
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
        }
    }
}

impl Shared {
    /// Runs a command that takes long; `then` gets its result. Returns the number of the job.
    pub fn start(
        &mut self,
        ui: &Ui<'_>,
        title: impl Into<String>,
        args: Vec<String>,
        then: impl FnOnce(&mut Model, &mut Ui<'_>, Result<Envelope, String>) + Send + 'static,
    ) -> u64 {
        self.jobs.started += 1;
        let number = self.jobs.started;
        self.jobs.list.insert(0, Job::new(number, title.into(), &args, Box::new(then)));
        // Those still running always stay.
        let mut ended = 0;
        self.jobs.list.retain(|job| {
            ended += usize::from(job.result.is_some());
            job.result.is_none() || ended <= KEEP
        });
        self.call(
            ui,
            move |client| client.start(&args),
            move |model, ui, started| {
                let jobs = &mut model.shared.jobs;
                let Some(job) = jobs.list.iter_mut().find(|job| job.number == number) else { return };
                match started {
                    Ok(id) => {
                        job.id = Some(id.clone());
                        if let Some(i) = jobs.early.iter().position(|(early, _)| *early == id) {
                            let (_, envelope) = jobs.early.swap_remove(i);
                            model.finish(ui, &id, Ok(envelope));
                        }
                    }
                    Err(error) => model.end(ui, number, Err(error)),
                }
                if model.shared.jobs.list.iter().all(|job| job.id.is_some() || job.result.is_some()) {
                    model.shared.jobs.early.clear();
                }
            },
        );
        number
    }

    /// Starts a job whose result is only reported, not shown on a screen.
    pub fn run(&mut self, ui: &Ui<'_>, title: impl Into<String>, args: Vec<String>) {
        let title = title.into();
        self.start(ui, title.clone(), args, move |model, ui, result| report(model, ui, &title, result));
    }

    pub fn cancel(&mut self, ui: &Ui<'_>, number: u64) {
        let Some(job) = self.jobs.list.iter_mut().find(|job| job.number == number) else { return };
        let Some(id) = job.id.clone() else { return };
        job.cancelled = true;
        self.call(
            ui,
            move |client| client.cancel(&id),
            |model, _, result| {
                if let Err(error) = result {
                    model.shared.error = Some(error);
                }
            },
        );
    }
}

/// Says how a job ended.
pub fn report(model: &mut Model, ui: &mut Ui<'_>, title: &str, result: Result<Envelope, String>) {
    if model.page == Page::Activity || result.as_ref().is_err_and(|e| e == CANCELLED) {
        return;
    }
    let partly = result.as_ref().is_ok_and(|envelope| !envelope.ok);
    let Answer { value, error, warnings } = answer::<Value>(result);
    if value.is_some_and(|v| !v.is_null()) && error.is_none() && warnings.is_empty() {
        let text = if partly { "Finished with problems" } else { "Finished" };
        let toast = message(ui, format_args!("{text}: {title}")).action("Details", Command::Activity);
        if partly {
            toast.warning()
        } else {
            toast.success()
        };
        return;
    }
    let why = error.unwrap_or_else(|| warnings.join("\n"));
    if why.is_empty() {
        message(ui, format_args!("Finished: {title}")).success();
        return;
    }
    let key = model.shared.problem.next(ui, model.page);
    message(ui, format_args!("Problems: {title}"))
        .warning()
        .description(gist(&why))
        .action("Details", Command::Activity)
        .key(key)
        .persistent();
}

/// The first line of `why`, with the next one if that only announces it ("yt-dlp failed:").
fn gist(why: &str) -> String {
    let count = why.lines().take_while(|line| line.trim_end().ends_with(':')).count() + 1;
    why.lines().take(count).collect::<Vec<_>>().join("\n")
}

impl Model {
    pub fn finish(&mut self, ui: &mut Ui<'_>, id: &JobId, result: Result<Envelope, String>) {
        match self.shared.jobs.find(id).map(|job| job.number) {
            Some(number) => self.end(ui, number, result),
            None => {
                let jobs = &mut self.shared.jobs;
                if let Ok(envelope) = result
                    && jobs.list.iter().any(|job| job.id.is_none() && job.result.is_none())
                {
                    jobs.early.push((id.clone(), envelope));
                }
            }
        }
    }

    fn end(&mut self, ui: &mut Ui<'_>, number: u64, result: Result<Envelope, String>) {
        let Some(job) = self.shared.jobs.list.iter_mut().find(|job| job.number == number) else { return };
        if job.result.is_some() {
            return;
        }
        let cancelled = job.cancelled && !result.as_ref().is_ok_and(|e| e.ok);
        job.cancelled = cancelled;
        job.ended = Some(now());
        job.result = Some(answer(result.clone()));
        let then = job.then.take();
        let title = job.title.clone();
        if cancelled {
            message(ui, format_args!("Cancelled: {title}"));
        }
        if let Some(then) = then {
            then(self, ui, if cancelled { Err(CANCELLED.into()) } else { result });
        }
    }

    /// Takes the results whose events did not come, and reads the library again.
    pub fn catch_up(&mut self, ui: &Ui<'_>) {
        self.shared.stale = true;
        self.shared.activity.reload();
        if self.shared.jobs.running() > 0 {
            self.shared.call(
                ui,
                |client| client.ended(),
                |model, ui, ended| match ended {
                    Ok(ended) => {
                        for (id, envelope) in ended {
                            model.finish(ui, &id, Ok(envelope));
                        }
                    }
                    Err(error) => model.shared.error = Some(error),
                },
            );
        }
    }

    /// The server is gone, and its jobs with it.
    pub fn lose_jobs(&mut self, ui: &mut Ui<'_>) {
        let running = self.shared.jobs.list.iter().filter(|job| job.id.is_some() && job.result.is_none());
        for number in running.map(|job| job.number).collect::<Vec<_>>() {
            let lost = "musicctl stopped while this ran. Part of it may have been done.";
            self.end(ui, number, Err(lost.into()));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::gist;

    #[test]
    fn a_heading_alone_is_no_reason() {
        assert_eq!(gist("yt-dlp failed:\nNo network\nRetrying"), "yt-dlp failed:\nNo network");
        assert_eq!(gist("No network\nRetrying"), "No network");
        assert_eq!(gist("failed:"), "failed:");
    }
}
