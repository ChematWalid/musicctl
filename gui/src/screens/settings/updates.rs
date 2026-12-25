//! The version of musicctl, and the way to a newer one.

use cpui::Ui;

use crate::components::update_state::{StateEvent, UpdateState};
use crate::nav::Command;
use crate::state::model::Model;
use crate::state::news::VERSION;

pub fn version(ui: &mut Ui<'_>, model: &mut Model) {
    let Model { shared, updates, .. } = model;
    let now = &updates.now;
    if now.value.is_none() && now.error.is_none() && !now.loading {
        updates.look_again();
    }
    let now = &updates.now;
    let state = UpdateState {
        version: VERSION,
        update: now.value.as_ref(),
        looking: now.loading,
        problems: [now.error.as_ref(), updates.problem.as_ref()],
        job: updates.getting().and_then(|job| shared.jobs.get(job)),
        comes_at_the_end: updates.comes_at_the_end(),
    };
    match state.show(ui) {
        Some(StateEvent::Look) => model.look_for_update(ui, true),
        Some(StateEvent::Show) => {
            let has_notes = now.value.as_ref().is_some_and(|it| it.is_newer || !it.notes.is_empty());
            ui.trigger(if has_notes { Command::SeeUpdate } else { Command::News });
        }
        Some(StateEvent::Cancel) => model.cancel_update(ui),
        None => {}
    }
}
