//! What is said when a job has ended.

use cpui::Ui;
use serde_json::Value;

use super::envelope::Envelope;
use super::jobs::CANCELLED;
use super::loaded::{Answer, answer};
use super::message::message;
use super::missing::Missing;
use super::model::Model;
use super::problem::Lead;
use super::refused::left;
use super::remedy::own_way;
use crate::nav::{Command, Page};
use crate::text::count_tracks;

impl Model {
    /// Says how a job with these `args` ended, and what comes next.
    pub(super) fn tell(
        &mut self,
        ui: &mut Ui<'_>,
        title: &str,
        args: &[String],
        result: Result<Envelope, String>,
    ) {
        let shared = &mut self.shared;
        shared.lists_of_songs.settle(args, &result);
        let told = |it: &Envelope| shared.tell_refused(ui, args, it) || shared.tell_added(ui, args, it);
        if !result.as_ref().is_ok_and(told) {
            report(self, ui, title, result);
            return;
        }
        let left = result.map_or(0, |it| left(&it.data));
        if left > 0 && self.page != Page::Activity {
            let toast = message(ui, format_args!("YouTube refuses for now: {} left", count_tracks(left)));
            toast
                .warning()
                .description("“Try again” gets the rest later.")
                .action("Details", Command::Activity);
        }
    }
}

/// Says how a job ended.
pub fn report(model: &mut Model, ui: &mut Ui<'_>, title: &str, result: Result<Envelope, String>) {
    if model.page == Page::Activity || result.as_ref().is_err_and(|e| e == CANCELLED) {
        return;
    }
    let missing = result.as_ref().ok().and_then(|it| Missing::of(&it.data)).filter(|missing| missing.is_all);
    let partly = result.as_ref().is_ok_and(|envelope| !envelope.ok) && missing.is_none();
    let Answer { value, error, warnings, .. } = answer::<Value>(result);
    let has_data = value.is_some_and(|v| !v.is_null());
    if error.is_none() && !partly {
        report_done(ui, title, missing.as_ref(), &warnings, has_data);
        return;
    }
    if has_data && error.is_none() && warnings.is_empty() {
        let toast = message(ui, format_args!("Finished with problems: {title}"));
        toast.action("Details", Command::Activity).warning();
        return;
    }
    let why = error.unwrap_or_else(|| warnings.join("\n").into());
    if why.is_hint {
        let toast = message(ui, &why.text).key("job-hint");
        model.shared.offer(toast, &why, Lead::Job);
        return;
    }
    let programs = model.shared.remedy(why.action).filter(|(_, command)| *command == Command::Programs);
    let (name, command) = programs.unwrap_or(("Details", Command::Activity));
    let key = model.shared.problem.next(ui, model.page);
    let toast = message(ui, format_args!("Problems: {title}")).warning().description(gist(&why)).key(key);
    if own_way(&why).is_some() {
        model.shared.offer(toast, &why, Lead::Failed).persistent();
    } else {
        toast.action(name, command).persistent();
    }
}

/// Says that a job did what it was asked for, and what is worth a look.
fn report_done(ui: &mut Ui<'_>, title: &str, missing: Option<&Missing>, warnings: &[String], details: bool) {
    let toast = message(ui, format_args!("Finished: {title}"));
    if let Some(missing) = missing {
        toast.warning().description(missing.in_words()).action("Show", missing.list()).persistent();
        return;
    }
    let toast = toast.success();
    let toast = if details { toast.action("Details", Command::Activity) } else { toast };
    if let Some(first) = warnings.first() {
        toast.description(gist(first));
    }
}

/// The first line of `why`, with the next one if that only announces it ("yt-dlp failed:").
fn gist(why: &str) -> String {
    let count = why.lines().take_while(|line| line.trim_end().ends_with(':')).count() + 1;
    why.lines().take(count).collect::<Vec<_>>().join("\n")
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
