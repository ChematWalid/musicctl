//! What comes and goes by itself: the work that runs, and that musicctl does not answer. It is in the sidebar,
//! between the playlists, which scroll, and what is below them. Where there is no room, it is two signs in a line
//! that is always there: nothing moves for it.

use cpui::{IconName, Ui};

use super::SidebarForm;
use crate::components::activity::cancel_button;
use crate::components::problem::offline;
use crate::state::jobs::Job;
use crate::theme::space;

/// Said while a change takes long.
const WORKING: &str = "Working on it…";

/// What there is to say now.
#[derive(Clone, Copy, Default)]
pub struct Now<'a> {
    /// Why musicctl does not answer.
    pub offline: Option<&'a str>,
    /// The work that started first, and how many more there are.
    pub job: Option<(&'a Job, usize)>,
    /// A change takes long. It is no job: nothing tells how far it is.
    pub slow: bool,
}

pub enum NowEvent {
    /// Show all work.
    Show,
    /// Cancel the work with this number.
    Cancel(u64),
}

impl<'a> Now<'a> {
    pub fn new(offline: Option<&'a str>, jobs: &'a [Job], slow: bool) -> Now<'a> {
        let mut running = jobs.iter().rev().filter(|job| job.result.is_none());
        Now { offline, job: running.next().map(|first| (first, running.count())), slow }
    }

    pub fn show(&self, ui: &mut Ui<'_>, form: SidebarForm) -> Option<NowEvent> {
        match form {
            SidebarForm::Rail => ui.column().w_fill().items_center().children(|ui| self.signs(ui)),
            SidebarForm::Full(_) => self.wide(ui),
        }
    }

    /// Each as an icon, with the rest as its tooltip.
    pub fn signs(&self, ui: &mut Ui<'_>) -> Option<NowEvent> {
        if let Some(why) = self.offline {
            let name = "No connection to musicctl";
            let sign = ui.button(name).icon(IconName::Warning).icon_only().ghost().small();
            sign.tooltip(format_args!("{name}: {why}"));
        }
        if self.slow {
            ui.button(WORKING).icon(IconName::Clock).icon_only().ghost().small().tooltip(WORKING);
        }
        let (job, _) = self.job?;
        let button = ui.button("Show activity").icon(IconName::Clock).icon_only().ghost().small();
        let about = [job.title.clone(), count(job)].join(" ");
        button.tooltip(about.trim_end()).clicked().then_some(NowEvent::Show)
    }

    fn wide(&self, ui: &mut Ui<'_>) -> Option<NowEvent> {
        if let Some(why) = self.offline {
            offline(ui, why);
        }
        if self.slow {
            ui.row().w_fill().px(space::SMALL).pt(space::SMALL).gap(space::SMALL).items_center().children(
                |ui| {
                    ui.spinner();
                    ui.text(WORKING).text_sm();
                },
            );
        }
        self.job.and_then(|(job, more)| work(ui, job, more))
    }
}

fn work(ui: &mut Ui<'_>, job: &Job, more: usize) -> Option<NowEvent> {
    let mut event = None;
    ui.column().w_fill().px(space::SMALL).pt(space::SMALL).gap(space::TIGHT).children(|ui| {
        ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
            ui.spinner();
            ui.text(&job.title).text_sm().truncate().w_fill();
        });
        ui.progress(job.fraction()).w_fill().aria_label(&job.title);
        let others = if more > 0 { format!("and {more} more") } else { String::new() };
        let about = [count(job), others].join(" ");
        if !about.trim().is_empty() {
            ui.text(about.trim()).muted().text_sm().tabular_nums(true).truncate();
        }
        ui.row().w_fill().gap(space::SMALL).justify_between().children(|ui| {
            if ui.button("Show").ghost().small().aria_label("Show activity").clicked() {
                event = Some(NowEvent::Show);
            }
            if cancel_button(ui, job) {
                event = Some(NowEvent::Cancel(job.number));
            }
        });
    });
    event
}

/// How far it is, in words. Downloads count to 100: the same as a percentage.
fn count(job: &Job) -> String {
    match job.total {
        100.0 => format!("{} %", job.done),
        total if total > 0.0 => format!("{} of {total}", job.done),
        _ => String::new(),
    }
}
