//! What a row of the queue has to take it out and to move it.

use cpui::{IconName, Theme, Ui};

use super::{Pass, QueueEvent};
use crate::components::drag_rows::Rows;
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

/// The handle that drags the song at `i`.
pub fn grip(ui: &mut Ui<'_>, track: &QueueTrack, i: usize, shown: bool) {
    let t = ui.theme();
    let quiet = Theme { foreground: t.border_strong, ..t };
    ui.with_theme(if shown { t } else { quiet }, |ui| {
        let grip = ui.button(format_args!("Drag {}", track.title)).icon(IconName::GripVertical);
        let grip = grip.icon_only().ghost().small().tab_stop(false).tooltip("Drag to move").response();
        ui.drag_source(&grip, || Rows(vec![i + 1]));
    });
}
