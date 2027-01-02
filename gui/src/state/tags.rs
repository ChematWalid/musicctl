//! What the tags of a song say, and changing that.

use cpui::Ui;
use serde::Deserialize;

use super::changes::FileChange;
use super::picked::Named;
use super::shared::Shared;
use super::undo::Undo;
use crate::args;

/// Id of the dialog.
pub const EDIT_TAGS: &str = "edit-tags";

/// Between several artists or genres.
const BETWEEN: &str = ";";

/// A tag that can be changed.
pub struct Field {
    /// As `tarab tag edit` calls it.
    id: &'static str,
    pub name: &'static str,
    /// A song needs it.
    pub needed: bool,
    pub hint: &'static str,
}

pub const FIELDS: [Field; 5] = [
    Field { id: "title", name: "Title", needed: true, hint: "" },
    Field { id: "artist", name: "Artist", needed: true, hint: "Several: Ann; Ben" },
    Field { id: "album", name: "Album", needed: false, hint: "" },
    Field { id: "year", name: "Year", needed: false, hint: "2016 or 2016-11-01" },
    Field { id: "genre", name: "Genre", needed: false, hint: "Several: Pop; Rock" },
];

/// The words in each of [`FIELDS`].
type Words = [String; FIELDS.len()];

/// What the dialog is filled with.
#[derive(Default)]
pub struct TagForm {
    pub song: Named,
    /// What the file says.
    before: Words,
    pub now: Words,
}

#[derive(Deserialize)]
struct Shown {
    /// `None`: this kind of file has no tags that can be changed.
    tags: Option<serde_json::Map<String, serde_json::Value>>,
}

impl TagForm {
    fn new(song: Named, tags: &serde_json::Map<String, serde_json::Value>) -> TagForm {
        let before = FIELDS.map(|field| {
            let values = tags.get(field.id).and_then(|values| values.as_array()).into_iter().flatten();
            values.filter_map(|value| value.as_str()).collect::<Vec<_>>().join("; ")
        });
        TagForm { song, now: before.clone(), before }
    }

    /// Whether something was changed, and nothing that a song needs is empty.
    pub fn is_ready(&self) -> bool {
        let needed = FIELDS.iter().zip(&self.now).filter(|(field, _)| field.needed);
        self.now != self.before && needed.into_iter().all(|(_, words)| !words.trim().is_empty())
    }

    /// The command that writes what was changed.
    fn command(&self) -> Vec<String> {
        let mut args = args!["tag", "edit"];
        for ((field, now), before) in FIELDS.iter().zip(&self.now).zip(&self.before) {
            if now != before {
                args.extend(values(now).map(|value| format!("--{}={value}", field.id)));
            }
        }
        args.extend(args!["--", self.song.file.as_str()]);
        args
    }
}

/// Each value in `words`; one that is empty if there is none, which removes the tag.
fn values(words: &str) -> impl Iterator<Item = &str> {
    let all: Vec<_> = words.split(BETWEEN).map(str::trim).filter(|value| !value.is_empty()).collect();
    if all.is_empty() { vec![""] } else { all }.into_iter()
}

impl Shared {
    /// Reads what the tags of `song` say, and opens the dialog.
    pub fn ask_for_tags(&self, ui: &Ui<'_>, song: Named) {
        let args = args!["show", "--", song.file.as_str()];
        self.call(
            ui,
            move |client| client.command(&args)?.data_or_problem::<Shown>(),
            |model, ui, shown| match shown {
                Ok(Shown { tags: Some(tags) }) => {
                    model.forms.tags = TagForm::new(song, &tags);
                    ui.open_dialog(EDIT_TAGS);
                }
                Ok(Shown { tags: None }) => {
                    let text = format!("{} is a file without tags that can be changed.", song.title);
                    model.shared.error = Some(text.into());
                }
                Err(error) => model.shared.error = Some(error),
            },
        );
    }

    /// Writes what was typed. The dialog stays open when that fails.
    pub fn save_tags(&mut self, ui: &Ui<'_>, form: &TagForm) {
        let done = format!("Saved the tags of {}", form.song.title);
        let undo = Undo::Tags(form.song.file.clone());
        self.change_file(ui, FileChange { args: form.command(), done, next: "Undo", undo }, |_, _| {});
        self.close_when_done(EDIT_TAGS);
    }

    /// Makes the tags of `file` what they were before the last change.
    pub fn undo_tags(&mut self, ui: &Ui<'_>, file: String) {
        let (args, done) = (args!["undo", format!("--tags={file}")], "The tags are as they were".to_owned());
        self.change_file(ui, FileChange { args, done, next: "Redo", undo: Undo::Tags(file) }, |_, _| {});
    }
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    fn form() -> TagForm {
        let tags = json!({"title": ["One"], "artist": ["Ann", "Ben"], "album": [], "year": ["2016"], "genre": ["Pop"]});
        let song = Named { file: "One.mp3".into(), ..Named::default() };
        TagForm::new(song, tags.as_object().unwrap())
    }

    #[test]
    fn only_what_was_changed_is_written() {
        let mut form = form();
        assert_eq!(form.now[1], "Ann; Ben");
        assert!(!form.is_ready(), "nothing was changed");
        form.now[1] = "Ann;  Cem ;".into();
        form.now[4] = " ".into();
        assert!(form.is_ready());
        let command = args!["tag", "edit", "--artist=Ann", "--artist=Cem", "--genre=", "--", "One.mp3"];
        assert_eq!(form.command(), command);
        form.now[0].clear();
        assert!(!form.is_ready(), "a song needs a title");
    }
}
