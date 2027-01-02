//! What a row of the queue has to take it out and to move it.

use cpui::{IconName, Ui};

use super::{Pass, QueueEvent};
use crate::components::draggable::grip;
use crate::state::queue::QueueTrack;

pub fn remove_button(ui: &mut Ui<'_>, track: &QueueTrack, at: usize, pass: &mut Pass) {
    let remove = ui.button(format_args!("Remove {} from Up next", track.title)).icon(IconName::Close);
    let remove = remove.icon_only().large().ghost().tab_stop(false).tooltip("Remove from Up next").response();
    if remove.clicked() {
        pass.event = Some(QueueEvent::Remove(vec![track.id.clone()]));
    }
    pass.on_button = remove.hovered().then_some(at).or(pass.on_button);
}

/// The handle that drags `track`, in row `at`.
pub fn handle(ui: &mut Ui<'_>, track: &QueueTrack, at: usize, pass: &mut Pass) {
    let used = grip(ui, &track.title, pass.is_shown(at));
    pass.on_button = used.hovered.then_some(at).or(pass.on_button);
    pass.held = used.held.then_some(at).or(pass.held);
}
