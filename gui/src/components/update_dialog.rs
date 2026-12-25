//! A newer version: what is new in it, and putting it in place.

use cpui::accesskit::Role;
use cpui::{Key, Response, Scrollbar, Sizing, Ui};

use super::activity::calling_off;
use super::notes::notes;
use super::own_keys::take_keys;
use super::problem::explained;
use crate::state::jobs::Job;
use crate::state::problem::Problem;
use crate::state::updates::{UPDATE, Update};
use crate::text::{bytes, full_day};
use crate::theme::{grown, size, space};

pub enum UpdateEvent {
    /// Get it, and put it in place.
    Begin,
    Later,
    Skip,
    /// Open the page of the release.
    Read,
    /// Stop what is under way.
    Cancel,
}

/// How far it is.
#[derive(Clone, Copy)]
pub enum Step<'a> {
    /// The user has to decide.
    Asks,
    /// Its files are on their way.
    Gets(Option<&'a Job>),
    /// It is put in place once nothing else runs.
    Waits,
}

pub struct UpdateView<'a> {
    pub update: &'a Update,
    pub step: Step<'a>,
    /// Why the last try did not work.
    pub problem: Option<&'a Problem>,
    /// What has to end first.
    pub running: Option<&'a str>,
    /// What the user typed and would lose; may be empty.
    pub unsaved: &'a str,
}

const KEYS: [Key; 6] = [Key::Up, Key::Down, Key::PageUp, Key::PageDown, Key::Home, Key::End];
const NOTES: &str = "What is new";

impl UpdateView<'_> {
    /// Open after `ui.open_dialog(UPDATE)`.
    pub fn show(&self, ui: &mut Ui<'_>) -> Option<UpdateEvent> {
        let Update { newest, is_newer, .. } = self.update;
        let title = if *is_newer {
            format!("musicctl {newest} is available")
        } else {
            format!("What is new in musicctl {newest}")
        };
        ui.dialog(UPDATE)
            .title(title)
            .children(|ui| {
                take_keys();
                ui.text(self.facts()).muted().text_sm().w_fill();
                self.notes(ui);
                self.hindrances(ui);
                match self.step {
                    Step::Asks => self.choices(ui),
                    Step::Gets(job) => self.progress(ui, job),
                    Step::Waits => self.waits(ui),
                }
            })
            .flatten()
    }

    fn facts(&self) -> String {
        let Update { published, size, installed, is_newer, .. } = self.update;
        let day = published.get(..10).map(full_day).unwrap_or_default();
        let size = if *is_newer && *size > 0 { bytes(*size) } else { String::new() };
        let own = if *is_newer { format!("You have {installed}") } else { String::new() };
        [day, size, own].into_iter().filter(|fact| !fact.is_empty()).collect::<Vec<_>>().join(" · ")
    }

    /// They scroll, with the arrow keys too, so that the buttons stay in sight.
    fn notes(&self, ui: &mut Ui<'_>) {
        let theme = ui.theme();
        let hint = if self.has_hindrance() { size::NOTES_HINT } else { 0.0 };
        let around = size::AROUND_DIALOG + grown(&theme, size::AROUND_NOTES + hint);
        let room = ui.window_size().1 - around;
        let height = room.clamp(size::NOTES_MIN, size::VERSIONS_MAX);
        let around = ui.stack().w_fill().h(height).border(1, theme.border).rounded(theme.radius);
        around.children(|ui| {
            let keys = ui.canvas(Sizing::FILL, height).keys(&KEYS).rounded(theme.radius);
            let keys = keys.aria_role(Role::Document).aria_label(NOTES).pointer_events_none().paint(|_| {});
            ui.focus_on_open(&keys);
            let area = ui
                .scroll()
                .scrollbar(Scrollbar::Auto)
                .fill()
                .px(space::MEDIUM)
                .py(space::SMALL)
                .gap(space::SMALL);
            let ((), area) = area.children_with_response(|ui| match self.update.notes.trim() {
                "" => drop(ui.text("Nothing was written about this version.").muted().w_fill()),
                text => notes(ui, text),
            });
            scroll_by_keys(ui, &keys, &area);
        });
    }

    fn has_hindrance(&self) -> bool {
        let is_told = self.running.is_some() || self.problem.is_some() || !self.unsaved.is_empty();
        self.update.is_newer && (is_told || !self.update.possible)
    }

    fn hindrances(&self, ui: &mut Ui<'_>) {
        let Update { is_newer, possible, why_not, .. } = self.update;
        if !is_newer {
            return;
        }
        if let Some(why) = self.problem {
            explained(ui, why);
        }
        if !possible {
            ui.alert(why_not).warning().title("musicctl cannot update itself here");
            return;
        }
        if !self.unsaved.is_empty() {
            ui.alert(format_args!("An update closes the GUI, and this is lost: {}.", self.unsaved)).warning();
        }
        if let Some(running) = self.running.filter(|_| matches!(self.step, Step::Asks)) {
            let text = format!("“{running}” still runs. The update can wait until that has ended.");
            ui.text(text).w_fill();
        }
    }

    fn choices(&self, ui: &mut Ui<'_>) -> Option<UpdateEvent> {
        let Update { is_newer, skipped, possible, .. } = self.update;
        let can = *is_newer && *possible;
        let about = if can { "The GUI closes and opens again. Music that plays goes on." } else { "" };
        let mut event = None;
        ui.row().w_fill().gap(space::MEDIUM).children(|ui| {
            ui.text(about).muted().text_sm().w_fill();
            let page = ui.rich_text(|line| drop(line.link("Read it on GitHub", ()))).text_sm();
            event = page.clicked_key().map(|()| UpdateEvent::Read);
        });
        ui.flow().w_fill().gap(space::SMALL).justify_end().children(|ui| {
            if *is_newer && !skipped && ui.button("Skip this version").ghost().clicked() {
                event = Some(UpdateEvent::Skip);
            }
            let leave = if *is_newer { "Later" } else { "Close" };
            if ui.button(leave).outline().clicked() {
                event = Some(UpdateEvent::Later);
            }
            let begin = match (self.running, self.problem) {
                (Some(_), _) => "Update after that",
                (None, Some(_)) => "Try again",
                (None, None) => "Update now",
            };
            if can && ui.button(begin).primary().clicked() {
                event = Some(UpdateEvent::Begin);
            }
        });
        event
    }

    fn progress(&self, ui: &mut Ui<'_>, job: Option<&Job>) -> Option<UpdateEvent> {
        let fraction = job.and_then(Job::fraction);
        let how_far = fraction.map(|part| format!(" {:.0} %", part * 100.0)).unwrap_or_default();
        ui.text(format_args!("Downloading…{how_far}")).tabular_nums(true).w_fill();
        ui.progress(fraction).w_fill().aria_label("Download of the new version");
        let (asked, can) = (job.is_some_and(|job| job.cancelled), job.is_some_and(Job::can_cancel));
        under_way(ui, asked, can || asked)
    }

    fn waits(&self, ui: &mut Ui<'_>) -> Option<UpdateEvent> {
        let text = match self.running {
            Some(running) => format!("The new version is here. The GUI restarts when “{running}” has ended."),
            None => "The GUI restarts…".to_owned(),
        };
        ui.text(&text).w_fill().aria_role(Role::Status).aria_label(&text);
        under_way(ui, false, true)
    }
}

/// The buttons while something is done. Whoever goes on working is asked before the GUI closes.
fn under_way(ui: &mut Ui<'_>, asked: bool, can: bool) -> Option<UpdateEvent> {
    let about = "Close this to go on working. A message says when the new version is ready.";
    ui.text(about).muted().text_sm().w_fill();
    let mut event = None;
    ui.flow().w_fill().gap(space::SMALL).justify_end().children(|ui| {
        if calling_off(ui, asked).disabled(asked || !can).clicked() {
            event = Some(UpdateEvent::Cancel);
        }
        if ui.button("Go on working").small().outline().clicked() {
            event = Some(UpdateEvent::Later);
        }
    });
    event
}

fn scroll_by_keys(ui: &mut Ui<'_>, keys: &Response, area: &Response) {
    let Some(metrics) = ui.scroll_metrics(area) else { return };
    let (line, page, end) = (size::NOTES_LINE, metrics.viewport - size::NOTES_LINE, metrics.max_offset());
    let ways = [-line, line, -page, page, -end, end];
    let way = KEYS.iter().zip(ways).find(|(key, _)| ui.key_pressed_on(keys, **key));
    if let Some((_, way)) = way {
        ui.set_scroll_offset(area, (metrics.offset + way).clamp(0.0, end));
    }
}
