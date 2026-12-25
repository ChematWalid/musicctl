//! What to do with the music when the window closes.

use cpui::Ui;

use crate::components::own_keys::take_keys;
use crate::state::window::WhenClosed;
use crate::theme::space;

/// Open after `ui.open_dialog(CLOSE)`.
pub const CLOSE: &str = "close";

/// Returns what was chosen; `remember` is whether that is for every time.
pub fn close_dialog(ui: &mut Ui<'_>, remember: &mut bool) -> Option<WhenClosed> {
    let mut choice = None;
    ui.dialog(CLOSE).title("Music is playing").children(|ui| {
        take_keys();
        let about = "Should it go on after the GUI closes? It is here again when you open the GUI.";
        ui.text(about).w_fill();
        ui.checkbox(remember, "Remember");
        ui.text("Settings, Playback can change this later.").muted().text_sm();
        ui.row().w_fill().gap(space::SMALL).justify_end().children(|ui| {
            if ui.button("Cancel").ghost().clicked() {
                ui.close_dialog(CLOSE);
            }
            if ui.button("Stop the music").outline().clicked() {
                choice = Some(WhenClosed::Stop);
            }
            if ui.button("Keep playing").primary().clicked() {
                choice = Some(WhenClosed::Keep);
            }
        });
    });
    choice
}
