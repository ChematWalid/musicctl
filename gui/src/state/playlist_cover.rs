//! Choosing a picture for a playlist, and giving it up again.

use cpui::{FileDialog, Ui};

use super::asked::CoverAction;
use super::shared::Shared;
use crate::args;

/// What Tarab takes as a cover.
const PICTURES: [&str; 4] = ["jpg", "jpeg", "png", "webp"];

impl Shared {
    pub fn change_cover(&mut self, ui: &mut Ui<'_>, playlist: &str, action: CoverAction) {
        match action {
            CoverAction::Choose => self.choose_cover(ui, playlist.to_owned()),
            CoverAction::Clear => self.ask_to_clear_cover(ui, playlist.to_owned()),
        }
    }

    fn choose_cover(&mut self, ui: &mut Ui<'_>, playlist: String) {
        let dialog = FileDialog::open_file().title(format!("Choose a cover for {playlist}"));
        self.choose(ui, dialog.filter("Pictures", &PICTURES), move |model, ui, files| {
            let image = format!("--image={}", files[0].to_string_lossy());
            let args = args!["playlist", "cover", image, "--", playlist.as_str()];
            model.shared.act(ui, args, format!("{playlist} has its own cover now"));
        });
    }

    /// Tarab deletes its copy of the picture, and no undo brings that back.
    fn ask_to_clear_cover(&mut self, ui: &mut Ui<'_>, playlist: String) {
        let title = format!("Use the covers of the songs for {playlist}?");
        let text = "Your picture is removed from Tarab, and this cannot be undone. The file that you chose it from \
                    stays where it is.";
        self.ask(ui, title, text, "Remove the picture", move |model, ui| {
            let args = args!["playlist", "cover", "--no-image", "--", playlist.as_str()];
            model.shared.act(ui, args, format!("{playlist} shows the covers of its songs"));
        });
    }
}
