//! All dialogs that can be in front of the page: the toolkit tells only of one by its name.

use cpui::Ui;

use super::navigation::OVER;
use crate::components::close_dialog::CLOSE;
use crate::components::run_details::DETAILS;
use crate::components::shortcut_list::SHORTCUTS;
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

pub(super) const ALL: [&str; 21] = [
    AFTER, BEFORE, CLOSE, DELETE, DETAILS, EDIT_TAGS, EXPORT, IMPORT, MERGE, OVER, PASSWORD, PLACE, PROGRAM,
    PROMPT, QUESTION, RELEASE, SECRET, SHORTCUTS, SLICE, UPDATE, VERSIONS,
];

pub(super) fn is_any_open(ui: &Ui<'_>) -> bool {
    ALL.iter().any(|dialog| ui.is_dialog_open(*dialog))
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
