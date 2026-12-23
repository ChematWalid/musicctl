//! Pushing playlists to YouTube Music: the question before it, and what came of it.

use cpui::Ui;
use serde::Deserialize;

use super::jobs::report;
use super::message::message;
use super::shared::Shared;
use crate::args;
use crate::nav::Command;
use crate::text::count_tracks;

/// Title of the job that pushes.
pub const PUSH: &str = "Push to YouTube Music";
/// The dialogs before and after it.
pub const BEFORE: &str = "push";
pub const AFTER: &str = "pushed";

/// Who can see a playlist that is new on YouTube Music, as value and text. The first unless somebody chooses.
pub const PRIVACY: [(&str, &str); 3] =
    [("PRIVATE", "Private: only you"), ("UNLISTED", "Unlisted: who has the link"), ("PUBLIC", "Public")];

/// What came of the push of one playlist.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Pushed {
    pub playlist: String,
    pub tracks: usize,
    pub pushed: usize,
    /// Songs that had a wrong video before.
    pub corrected: usize,
    /// Whether YouTube shows them; `None`: nothing was pushed.
    pub confirmed: Option<bool>,
    pub in_order: Option<bool>,
    songs: Vec<Song>,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Song {
    pub label: String,
    /// `None`: it was left out.
    video_id: Option<String>,
    /// The wrong video that it had.
    was: Option<String>,
    /// Why it was left out.
    pub problem: String,
}

impl Pushed {
    pub fn left_out(&self) -> Vec<&Song> {
        self.songs.iter().filter(|song| song.video_id.is_none()).collect()
    }

    /// The songs that have the right video now. One without any is left out.
    pub fn put_right(&self) -> Vec<&Song> {
        self.songs.iter().filter(|song| song.video_id.is_some() && song.was.is_some()).collect()
    }
}

/// The push that is asked about, and the last one that ended.
#[derive(Default)]
pub struct Push {
    pub question: String,
    /// The command.
    pub args: Vec<String>,
    pub done: Vec<Pushed>,
}

#[derive(Deserialize)]
struct Results {
    results: Vec<Pushed>,
}

impl Shared {
    /// Asks, then replaces these playlists on YouTube Music, all of them if none is named.
    pub fn ask_to_push(&mut self, ui: &mut Ui<'_>, names: &[String], privacy: &str) {
        let what = if names.is_empty() { "all playlists".to_owned() } else { names.join(", ") };
        let seen = match privacy {
            "PUBLIC" => "Everybody can find those that are new there.",
            "UNLISTED" => "Who has the link can see those that are new there.",
            _ => "Only you can see those that are new there.",
        };
        self.push.question = format!(
            "Songs that you added only on YouTube Music are lost there, unless you pull first. \
             This pushes {what}. {seen}"
        );
        self.push.args = push_command(names, privacy);
        ui.open_dialog(BEFORE);
    }

    /// Does what was asked about.
    pub fn push(&mut self, ui: &Ui<'_>) {
        let args = self.push.args.clone();
        self.start(ui, PUSH, args, |model, ui, result| {
            // One that left songs out counts as failed, and has its results too.
            let found = result.as_ref().ok().map(|it| serde_json::from_value::<Results>(it.data.clone()));
            let Some(Ok(Results { results })) = found else {
                report(model, ui, PUSH, result);
                return;
            };
            say(ui, &results);
            model.shared.push.done = results;
        });
    }
}

/// The result in short; the rest is in the dialog.
fn say(ui: &mut Ui<'_>, results: &[Pushed]) {
    let sum = |count: fn(&Pushed) -> usize| results.iter().map(count).sum::<usize>();
    let (corrected, left_out) = (sum(|it| it.corrected), sum(|it| it.left_out().len()));
    let mut more = Vec::new();
    if corrected > 0 {
        more.push(format!("{corrected} had a wrong video before."));
    }
    if left_out > 0 {
        more.push(format!("{} left out.", count_tracks(left_out)));
    }
    if results.iter().any(|it| it.confirmed == Some(false)) {
        more.push("YouTube does not show all of them yet.".to_owned());
    }
    let toast = message(ui, format_args!("Pushed {}", count_tracks(sum(|it| it.pushed))));
    let toast = toast.description(more.join(" ")).action("Details", Command::Pushed);
    if left_out > 0 {
        toast.warning()
    } else {
        toast.success()
    };
}

/// Pushes the playlists `names`, or all of them if there is none.
pub fn push_command(names: &[String], privacy: &str) -> Vec<String> {
    let mut args = args!["push", "ytmusic", format!("--privacy={privacy}")];
    args.push(if names.is_empty() { "--all" } else { "--" }.into());
    args.extend_from_slice(names);
    args
}
