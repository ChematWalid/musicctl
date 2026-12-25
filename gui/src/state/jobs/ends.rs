//! How a job ends: by itself, cancelled, or with the server.

use cpui::Ui;
use serde_json::Value;

use super::{CANCELLED, Job};
use crate::state::client::JobId;
use crate::state::envelope::Envelope;
use crate::state::loaded::answer;
use crate::state::message::message;
use crate::state::missing::{Missing, asked, without_missing};
use crate::state::model::Model;
use crate::state::waiting::missing_program;
use crate::text::now;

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

    pub(super) fn end(&mut self, ui: &mut Ui<'_>, number: u64, result: Result<Envelope, String>) {
        let Some(job) = self.shared.jobs.list.iter_mut().find(|job| job.number == number) else { return };
        if job.result.is_some() {
            return;
        }
        let cancelled = job.cancelled && !result.as_ref().is_ok_and(|e| e.ok);
        job.cancelled = cancelled;
        job.ended = Some(now());
        let data = result.as_ref().map_or(&Value::Null, |envelope| &envelope.data);
        let asked = asked(data);
        job.missing = Missing::of(data);
        job.result = Some(without_missing(answer(result.clone()), job.missing.as_ref()));
        let (then, tried) = (job.then.take(), std::mem::take(&mut job.tried));
        self.shared.stale = true;
        let (title, args, by_itself) = (job.title.clone(), job.args.clone(), job.by_itself);
        asked.into_iter().rev().for_each(|song| self.shared.refusals.note(song));
        if cancelled {
            message(ui, format_args!("Cancelled: {title}"));
        }
        let Some(then) = then else { return };
        if cancelled {
            then(self, ui, Err(CANCELLED.into()));
        } else if let Some(program) = missing_program(&result).filter(|_| !by_itself) {
            self.run_with_program(ui, program, Job { tried, ..Job::new(number, title, args, then) }, result);
        } else {
            then(self, ui, result);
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
                    Err(error) => model.shared.error = Some(error.into()),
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
