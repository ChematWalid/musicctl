//! What a row of the queue has to take it out and to move it.

use cpui::{IconName, Ui};

use super::{Carried, Pass, QueueEvent};
use crate::components::drag_rows::handle;
use crate::state::queue::QueueTrack;

pub fn remove_button(ui: &mut Ui<'_>, track: &QueueTrack, at: usize, pass: &mut Pass) {
    let remove = ui.button(format_args!("Remove {} from the queue", track.title)).icon(IconName::Close);
    let remove =
        remove.icon_only().large().ghost().tab_stop(false).tooltip("Remove from the queue").response();
    if remove.clicked() {
        pass.event = Some(QueueEvent::Remove(track.id.clone()));
    }
    pass.on_button = remove.hovered().then_some(at).or(pass.on_button);
}

/// The handle that drags `track`.
pub fn grip(ui: &mut Ui<'_>, track: &QueueTrack, shown: bool) {
    handle(ui, &track.title, shown, || Carried(track.id.clone()));
}
