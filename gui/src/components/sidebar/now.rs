//! What comes and goes by itself: the work that runs, and that musicctl does not answer. It is in the sidebar,
//! between the playlists, which scroll, and what is below them, or in a low window at the end: nothing moves for it.

use cpui::{IconName, Ui};

use super::SidebarForm;
use crate::components::activity::cancel_button;
use crate::components::problem::offline;
use crate::state::jobs::Job;
use crate::theme::space;

/// What there is to say now.
#[derive(Clone, Copy, Default)]
pub struct Now<'a> {
    /// Why musicctl does not answer.
    pub offline: Option<&'a str>,
    /// The work that started first, and how many more there are.
    pub job: Option<(&'a Job, usize)>,
}

pub enum NowEvent {
    /// Show all work.
    Show,
    /// Cancel the work with this number.
    Cancel(u64),
}

impl Now<'_> {
    pub fn show(&self, ui: &mut Ui<'_>, form: SidebarForm) -> Option<NowEvent> {
        match form {
            SidebarForm::Rail => self.icons(ui),
            SidebarForm::Full(_) => self.wide(ui),
        }
    }

    fn icons(&self, ui: &mut Ui<'_>) -> Option<NowEvent> {
        let mut event = None;
        ui.column().w_fill().items_center().children(|ui| {
            if let Some(why) = self.offline {
                let name = "No connection to musicctl";
                let sign = ui.button(name).icon(IconName::Warning).icon_only().ghost();
                sign.tooltip(format_args!("{name}: {why}"));
            }
            if let Some((job, _)) = self.job {
                let button = ui.button("Show activity").icon(IconName::Clock).icon_only().ghost();
                let about = [job.title.clone(), count(job)].join(" ");
                event = button.tooltip(about.trim_end()).clicked().then_some(NowEvent::Show);
            }
        });
        event
    }

    fn wide(&self, ui: &mut Ui<'_>) -> Option<NowEvent> {
        if let Some(why) = self.offline {
            offline(ui, why);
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
