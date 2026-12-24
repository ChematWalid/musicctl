//! What Home says before there is anything to play, or before the user allowed what it needs.

use cpui::{IconName, Ui};

use super::empty::empty_with;
use crate::theme::{size, space};

/// Where music can come from.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FirstStep {
    /// A folder with songs becomes the library.
    Folder,
    /// Log in to a service.
    Connect,
    /// Download one song.
    Link,
}

/// For a library without any song.
pub fn first_steps(ui: &mut Ui<'_>) -> Option<FirstStep> {
    let about = "Add the songs of a folder, get your playlists from a service, or begin with one song.";
    let mut chosen = None;
    empty_with(ui, IconName::Music, "Add your music", about, |ui| {
        ui.flow().w_fill().gap(space::SMALL).justify_center().children(|ui| {
            if ui.button("Add songs from a folder").icon(IconName::Folder).primary().clicked() {
                chosen = Some(FirstStep::Folder);
            }
            if ui.button("Connect Spotify or YouTube Music").icon(IconName::Link).outline().clicked() {
                chosen = Some(FirstStep::Connect);
            }
            if ui.button("Add a song by link").icon(IconName::Download).outline().clicked() {
                chosen = Some(FirstStep::Link);
            }
        });
        ui.column().w_fill().pt(space::SMALL).items_center().children(|ui| {
            let folder =
                "The songs in the folder and in those inside it are copied, unless you choose otherwise.";
            ui.text(folder).muted().text_sm();
        });
    });
    chosen
}

/// Asks once whether songs may be recommended. Returns the answer; `answering` while it is being saved.
pub fn ask_for_suggestions(ui: &mut Ui<'_>, answering: bool) -> Option<bool> {
    ui.row().w_fill().gap(space::LARGE).items_center().children(|ui| {
        let words = "Songs that you do not have yet can be shown here. To find them, the names of songs that \
                     you play, and the genres and artists that you like, are sent to YouTube Music, about once a \
                     day. Nothing is downloaded until you \
                     choose it.";
        ui.column().w_fill().max_w(size::FORM).children(|ui| drop(ui.text(words).muted().w_fill()));
        let yes = ui.button("Allow").large().outline().disabled(answering);
        let yes = yes.aria_label("Allow recommended songs").clicked();
        let no = ui.button("No, thanks").large().ghost().disabled(answering);
        let no = no.aria_label("No recommended songs").clicked();
        (yes || no).then_some(yes)
    })
}
