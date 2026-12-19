//! Commands that take long: their progress above the player bar, and the Activity screen.

use cpui::{IconName, Ui};

use crate::app::{Command, Gui, Page};
use crate::client::{Envelope, JobId};
use crate::shared::{Answer, Shared, answer};
use crate::widgets::{facts, problem};

/// Jobs kept in the list after they ended.
const KEEP: usize = 30;
/// Key of the toast about a failed job.
const PROBLEM: &str = "problem";
const CANCELLED: &str = "Cancelled.";

type Done = Box<dyn FnOnce(&mut Gui, &mut Ui<'_>, Result<Envelope, String>) + Send>;

#[derive(Default)]
pub struct Jobs {
    /// Newest first.
    list: Vec<Job>,
    started: u64,
    /// Results that came before the server said which job they belong to.
    early: Vec<(JobId, Envelope)>,
}

struct Job {
    number: u64,
    /// `None` until the server has accepted it.
    id: Option<JobId>,
    title: String,
    done: f64,
    total: f64,
    message: String,
    log: Vec<String>,
    cancelled: bool,
    result: Option<Answer<serde_json::Value>>,
    then: Option<Done>,
}

impl Jobs {
    pub fn running(&self) -> usize {
        self.list.iter().filter(|job| job.result.is_none()).count()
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
    /// Runs a command that takes long; `then` gets its result.
    pub fn start(
        &mut self,
        ui: &Ui<'_>,
        title: impl Into<String>,
        args: Vec<String>,
        then: impl FnOnce(&mut Gui, &mut Ui<'_>, Result<Envelope, String>) + Send + 'static,
    ) {
        self.jobs.started += 1;
        let number = self.jobs.started;
        self.jobs.list.insert(
            0,
            Job {
                number,
                id: None,
                title: title.into(),
                done: 0.0,
                total: 0.0,
                message: String::new(),
                log: Vec::new(),
                cancelled: false,
                result: None,
                then: Some(Box::new(then)),
            },
        );
        // Those still running always stay.
        let mut ended = 0;
        self.jobs.list.retain(|job| {
            ended += usize::from(job.result.is_some());
            job.result.is_none() || ended <= KEEP
        });
        self.call(
            ui,
            move |client| client.start(&args),
            move |gui, ui, started| {
                let jobs = &mut gui.shared.jobs;
                let Some(job) = jobs.list.iter_mut().find(|job| job.number == number) else { return };
                match started {
                    Ok(id) => {
                        job.id = Some(id.clone());
                        if let Some(i) = jobs.early.iter().position(|(early, _)| *early == id) {
                            let (_, envelope) = jobs.early.swap_remove(i);
                            gui.finish(ui, &id, Ok(envelope));
                        }
                    }
                    Err(error) => gui.end(ui, number, Err(error)),
                }
                if gui.shared.jobs.list.iter().all(|job| job.id.is_some() || job.result.is_some()) {
                    gui.shared.jobs.early.clear();
                }
            },
        );
    }

    /// Starts a job whose result is only reported, not shown on a screen.
    pub fn run(&mut self, ui: &Ui<'_>, title: impl Into<String>, args: Vec<String>) {
        let title = title.into();
        self.start(ui, title.clone(), args, move |gui, ui, result| report(gui, ui, &title, result));
    }

    fn cancel(&mut self, ui: &Ui<'_>, number: u64) {
        let Some(job) = self.jobs.list.iter_mut().find(|job| job.number == number) else { return };
        let Some(id) = job.id.clone() else { return };
        job.cancelled = true;
        self.call(
            ui,
            move |client| client.cancel(&id),
            |gui, _, result| {
                if let Err(error) = result {
                    gui.shared.error = Some(error);
                }
            },
        );
    }
}

/// Says how a job ended.
pub fn report(gui: &Gui, ui: &mut Ui<'_>, title: &str, result: Result<Envelope, String>) {
    if gui.page == Page::Activity || result.as_ref().is_err_and(|e| e == CANCELLED) {
        return;
    }
    let Answer { value, error, warnings } = answer::<serde_json::Value>(result);
    if value.is_some_and(|v| !v.is_null()) && error.is_none() && warnings.is_empty() {
        ui.toast(format_args!("Finished: {title}")).success().action("Details", Command::Activity);
        return;
    }
    let why = error.unwrap_or_else(|| warnings.join("\n"));
    if why.is_empty() {
        ui.toast(format_args!("Finished: {title}")).success();
        return;
    }
    let first = why.lines().next().unwrap_or_default().to_owned();
    ui.toast(format_args!("Problems: {title}"))
        .warning()
        .description(first)
        .action("Details", Command::Activity)
        .key(PROBLEM)
        .persistent();
}

impl Gui {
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
        job.result = Some(answer(result.clone()));
        let then = job.then.take();
        let title = job.title.clone();
        if cancelled {
            ui.toast(format_args!("Cancelled: {title}"));
        }
        if let Some(then) = then {
            then(self, ui, if cancelled { Err(CANCELLED.into()) } else { result });
        }
    }

    /// Takes the results whose events did not come, and reads the library again.
    pub fn catch_up(&mut self, ui: &Ui<'_>) {
        self.shared.stale = true;
        if self.shared.jobs.running() > 0 {
            self.shared.call(
                ui,
                |client| client.ended(),
                |gui, ui, ended| match ended {
                    Ok(ended) => {
                        for (id, envelope) in ended {
                            gui.finish(ui, &id, Ok(envelope));
                        }
                    }
                    Err(error) => gui.shared.error = Some(error),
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

/// The jobs that run now, in one line.
pub fn strip(ui: &mut Ui<'_>, shared: &mut Shared) {
    let running = shared.jobs.running();
    let Some(job) = shared.jobs.list.iter().rev().find(|job| job.result.is_none()) else { return };
    let number = job.number;
    let mut cancel = false;
    ui.row().w_fill().px(16).py(8).gap(12).items_center().bg_surface().children(|ui| {
        ui.spinner();
        ui.text(&job.title).truncate();
        let of = job.total > 0.0;
        ui.progress(of.then(|| job.done / job.total)).w(120).aria_label(&job.title);
        if of {
            // Downloads count to 100: the same as a percentage.
            let count = match job.total {
                100.0 => format!("{} %", job.done),
                total => format!("{} of {total}", job.done),
            };
            ui.text(count).muted().text_sm().tabular_nums(true);
        }
        ui.text(&job.message).muted().text_sm().truncate().w_fill();
        if running > 1 {
            ui.text(format_args!("and {} more", running - 1)).muted().text_sm();
        }
        if ui.button("Show").ghost().small().aria_label("Show activity").clicked() {
            ui.trigger(Command::Activity);
        }
        cancel = cancel_button(ui, job);
    });
    if cancel {
        shared.cancel(ui, number);
    }
}

fn cancel_button(ui: &mut Ui<'_>, job: &Job) -> bool {
    let text = if job.cancelled { "Cancelling…" } else { "Cancel" };
    ui.button(text)
        .outline()
        .small()
        .aria_label(format_args!("Cancel {}", job.title))
        .disabled(job.cancelled || job.id.is_none())
        .clicked()
}

/// The Activity screen.
pub fn screen(ui: &mut Ui<'_>, shared: &mut Shared) {
    ui.close_toast(PROBLEM);
    ui.title("Activity");
    if shared.jobs.list.is_empty() {
        ui.empty("Nothing has run yet")
            .icon(IconName::Clock)
            .description("Syncs, downloads and other long work appear here with their results.");
        return;
    }
    let mut cancel = None;
    ui.scroll().fill().gap(12).children(|ui| {
        for (i, job) in shared.jobs.list.iter().enumerate() {
            ui.key(job.number, |ui| {
                ui.card().w_fill().children(|ui| {
                    ui.row().w_fill().gap(8).items_center().children(|ui| {
                        ui.heading(&job.title).truncate().w_fill();
                        match &job.result {
                            None => {
                                ui.spinner();
                                if cancel_button(ui, job) {
                                    cancel = Some(job.number);
                                }
                            }
                            Some(_) if job.cancelled => drop(ui.badge("Cancelled")),
                            Some(Answer { error: Some(_), value: None, .. }) => {
                                drop(ui.badge("Failed").danger());
                            }
                            Some(Answer { error, warnings, .. })
                                if error.is_some() || !warnings.is_empty() =>
                            {
                                drop(ui.badge("Finished with problems").warning());
                            }
                            Some(_) => drop(ui.badge("Finished").success()),
                        }
                    });
                    if job.result.is_none() {
                        ui.progress((job.total > 0.0).then(|| job.done / job.total)).w_fill();
                        if !job.message.is_empty() {
                            ui.text(&job.message).muted().text_sm().w_fill();
                        }
                    }
                    if let Some(Answer { value, error, warnings }) = &job.result {
                        for text in error.iter().chain(warnings) {
                            problem(ui, text);
                        }
                        if let Some(value) = value.as_ref().filter(|value| !value.is_null()) {
                            ui.collapsible("Results").default_open(i == 0).children(|ui| facts(ui, value));
                        }
                    }
                    if !job.log.is_empty() {
                        ui.collapsible(format!("Log ({})", job.log.len())).children(|ui| {
                            ui.column().w_fill().gap(2).children(|ui| {
                                for line in &job.log {
                                    ui.text(line).mono().text_sm().muted().w_fill().selectable();
                                }
                            });
                        });
                    }
                });
            });
        }
    });
    if let Some(number) = cancel {
        shared.cancel(ui, number);
    }
}
