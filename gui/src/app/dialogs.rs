//! All dialogs that can be in front of the page: the toolkit tells only of one by its name.

use cpui::Ui;

use super::Gui;
use super::navigation::OVER;
use crate::components::close_dialog::CLOSE;
use crate::components::lyrics_form::{FormEvent, Heard, lyrics_form};
use crate::components::run_details::DETAILS;
use crate::components::shortcut_list::SHORTCUTS;
use crate::state::client::State;
use crate::state::lyrics_form::EDIT_LYRICS;
use crate::state::model::Model;
use crate::state::phone::PASSWORD;
use crate::state::placing::PLACE;
use crate::state::playlists::{EXPORT, IMPORT, MERGE, SLICE};
use crate::state::push::{AFTER, BEFORE};
use crate::state::questions::{PROMPT, QUESTION};
use crate::state::secrets::SECRET;
use crate::state::smart::DELETE;
use crate::state::tags::EDIT_TAGS;
use crate::state::updates::{RELEASE, UPDATE};
use crate::state::versions::VERSIONS;
use crate::state::waiting::PROGRAM;

pub(super) const ALL: [&str; 22] = [
    AFTER,
    BEFORE,
    CLOSE,
    DELETE,
    DETAILS,
    EDIT_LYRICS,
    EDIT_TAGS,
    EXPORT,
    IMPORT,
    MERGE,
    OVER,
    PASSWORD,
    PLACE,
    PROGRAM,
    PROMPT,
    QUESTION,
    RELEASE,
    SECRET,
    SHORTCUTS,
    SLICE,
    UPDATE,
    VERSIONS,
];

pub(super) fn is_any_open(ui: &Ui<'_>) -> bool {
    ALL.iter().any(|dialog| ui.is_dialog_open(*dialog))
}

impl Gui {
    /// The one for the lyrics of a song, which can play it.
    pub(super) fn lyrics_dialog(&mut self, ui: &mut Ui<'_>) {
        let Model { shared, forms, player, .. } = &mut self.model;
        let (song, now) = (forms.lyrics.form.song.clone(), &player.now);
        let is_here = player.current().is_some_and(|(file, _)| file == song.file);
        let position = player.position(ui).filter(|_| is_here);
        let heard = Heard { position, playing: is_here && now.state == State::Playing };
        let known = (shared.editing, shared.questions.why_refused(EDIT_LYRICS));
        match lyrics_form(ui, &mut forms.lyrics.form, heard, known) {
            Some(FormEvent::Play) if is_here => player.toggle(ui, shared),
            Some(FormEvent::Play) => shared.play_song(ui, &song.file),
            Some(FormEvent::Save) => shared.save_lyrics(ui, &mut forms.lyrics.form),
            Some(FormEvent::Remove) => shared.remove_lyrics(ui, &song),
            Some(FormEvent::WriteAgain) => shared.ask_to_write_again(ui, song),
            None => {}
        }
        forms.lyrics.follow(ui);
    }
}

#[cfg(test)]
mod tests {
    use std::collections::BTreeSet;
    use std::path::Path;

    /// The names of the dialogs that the sources in `folder` open.
    fn opened(folder: &Path, found: &mut BTreeSet<String>) {
        for path in folder.read_dir().unwrap().map(|entry| entry.unwrap().path()) {
            if path.is_dir() {
                opened(&path, found);
                continue;
            }
            if path.extension().is_none_or(|kind| kind != "rs") {
                continue;
            }
            let text = std::fs::read_to_string(&path).unwrap();
            let calls = ["ui.open_dialog(", "Dialog("].into_iter().flat_map(|open| text.split(open).skip(1));
            let names = calls.filter_map(|call| Some(call.split_once(')')?.0));
            let is_constant = |name: &&str| name.chars().all(|it| it.is_ascii_uppercase() || it == '_');
            found.extend(names.filter(is_constant).map(str::to_owned));
        }
    }

    #[test]
    fn every_dialog_that_is_opened_is_known() {
        let mut found = BTreeSet::new();
        opened(&Path::new(env!("CARGO_MANIFEST_DIR")).join("src"), &mut found);
        let (_, list) = include_str!("dialogs.rs").split_once("const ALL:").unwrap();
        let (list, _) = list.split_once("];").unwrap();
        let missing: Vec<_> = found.iter().filter(|name| !list.contains(name.as_str())).collect();
        assert!(missing.is_empty() && found.len() > 10, "{missing:?} of {found:?}");
    }
}
