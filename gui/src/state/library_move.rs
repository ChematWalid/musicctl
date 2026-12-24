//! Moving the library to another folder: what it means, and doing it.

use cpui::Ui;
use serde::Deserialize;

use super::job_report::report;
use super::loaded::answer;
use super::message::message;
use super::shared::Shared;
use crate::args;
use crate::text::{bytes, count_tracks};

/// The names of the jobs.
const LOOK: &str = "Look at the move of the library";
const MOVE: &str = "Move the library";

/// What a move did, or would do.
#[derive(Default, Deserialize)]
#[serde(default)]
struct Moved {
    songs: usize,
    size: u64,
    /// On one drive: nothing is copied.
    linked: bool,
    left: Vec<String>,
    notes: Vec<String>,
}

impl Moved {
    fn question(&self) -> String {
        let songs = format!("{} ({})", count_tracks(self.songs), bytes(self.size));
        let how = if self.linked {
            "It is on the same drive, so nothing has to be copied."
        } else {
            "Every file is copied and compared. Only then the old one is deleted."
        };
        let left = match self.left.len() {
            0 => String::new(),
            1 => "1 file in the old folders is not from musicctl and stays there.".to_owned(),
            n => format!("{n} files in the old folders are not from musicctl and stay there."),
        };
        let lines = [vec![format!("{songs} and all playlists go there. {how}"), left], self.notes.clone()];
        lines.concat().into_iter().filter(|line| !line.is_empty()).collect::<Vec<_>>().join(" ")
    }
}

impl Shared {
    /// Finds out what moving the library to `folder` means, asks, and moves it.
    pub fn ask_to_move(&mut self, ui: &Ui<'_>, folder: String) {
        let dry = args!["--dry-run", "library", "move", "--", folder.as_str()];
        self.start(ui, LOOK, dry, move |model, ui, result| {
            let Some(would) = answer::<Moved>(result.clone()).value else {
                report(model, ui, LOOK, result);
                return;
            };
            let title = format!("Move the library to {folder}?");
            model.shared.ask(ui, title, would.question(), "Move", move |model, ui| {
                model.shared.move_library(ui, &args!["--", folder.as_str()]);
            });
        });
    }

    /// Moves the library, goes on with a move, or forgets it.
    pub fn move_library(&mut self, ui: &Ui<'_>, options: &[String]) {
        let args = [&args!["library", "move"], options].concat();
        let ends = options.iter().any(|option| option == "--give-up");
        self.start(ui, MOVE, args, move |model, ui, result| {
            match answer::<Moved>(result.clone()).value {
                Some(_) if ends => drop(message(ui, "The move is forgotten. Nothing was deleted.")),
                Some(moved) => {
                    let toast = message(ui, format_args!("Moved {}", count_tracks(moved.songs))).success();
                    if !moved.notes.is_empty() {
                        toast.description(moved.notes.join(" ")).persistent();
                    }
                }
                None => report(model, ui, MOVE, result),
            }
            model.library_is_another();
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_question_says_what_a_move_does() {
        let near = Moved { songs: 2, size: 3 << 30, linked: true, ..Moved::default() };
        let said = "2 songs (3.0 GB) and all playlists go there. It is on the same drive, so nothing has to be copied.";
        assert_eq!(near.question(), said);
        let far = Moved { linked: false, left: vec!["a".into()], notes: vec!["Look.".into()], ..near };
        assert!(far.question().contains("copied and compared"), "{}", far.question());
        assert!(
            far.question().ends_with("1 file in the old folders is not from musicctl and stays there. Look.")
        );
    }
}
