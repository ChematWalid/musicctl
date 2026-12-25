//! What this version has that the one before had not.

use cpui::{Key, Ui};

use super::notes_box::{WHAT_IS_NEW, day, notes_box};
use super::own_keys::take_keys;
use crate::state::updates::{RELEASE, Release};
use crate::theme::{size, space};

pub enum ReleaseEvent {
    Close,
    /// Open its page.
    Read,
}

/// Open after `ui.open_dialog(RELEASE)`. `updated` says that this is the first start of it.
pub fn release_dialog(ui: &mut Ui<'_>, release: &Release<'_>, updated: bool) -> Option<ReleaseEvent> {
    let Release { version, published, notes } = release;
    let mut event = None;
    ui.dialog(RELEASE).title(format_args!("{WHAT_IS_NEW} in musicctl {version}")).children(|ui| {
        take_keys();
        ui.row().w_fill().gap(space::MEDIUM).children(|ui| {
            if updated {
                ui.text(format_args!("Updated to musicctl {version}")).muted().text_sm();
            }
            ui.text(day(published)).muted().text_sm().w_fill();
        });
        let keys = notes_box(ui, notes, size::AROUND_NOTES);
        ui.focus_on_open(&keys);
        if ui.key_pressed_on(&keys, Key::Enter) {
            event = Some(ReleaseEvent::Close);
        }
        ui.row().w_fill().gap(space::MEDIUM).items_center().justify_between().children(|ui| {
            let page = ui.rich_text(|line| {
                line.link("Read it on GitHub", ());
            });
            if page.text_sm().clicked_key().is_some() {
                event = Some(ReleaseEvent::Read);
            }
            if ui.button("Close").primary().clicked() {
                event = Some(ReleaseEvent::Close);
            }
        });
    });
    event
}
