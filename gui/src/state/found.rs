//! What can be done with the result of a query: never by running a query again that changes something.

use cpui::Ui;
use serde_json::{Value, json};

use super::changes::report_saved;
use super::client::Client;
use super::library::{Source, Track};
use super::pipeline::pick;
use super::shared::Shared;
use crate::args;

impl Shared {
    /// Plays what `query` found, in its order if asking again is harmless; else, or without a
    /// `query`, the `files`, in the order of the library. Begins at the song `from`, if there is one.
    pub fn play_found(
        &mut self,
        ui: &Ui<'_>,
        query: Option<String>,
        mut files: Vec<String>,
        from: Option<String>,
    ) {
        let asked = [query.iter().chain(&from).cloned().collect(), files.clone()].concat();
        self.play_with(ui, asked, move |client| {
            let again = query.filter(|query| repeats(client, query));
            let tracks = match &again {
                Some(query) => query.trim().trim_end_matches(';').to_owned(),
                None => {
                    files.sort_unstable();
                    files.dedup();
                    pick(&Source::Library, &files)
                }
            };
            let place = from.and_then(|from| files.iter().position(|file| *file == from));
            let start = place.map_or(String::new(), |place| format!(" --start {}", place + 1));
            args!["query", "--", format!("{tracks} | play --background{start}")]
        });
    }

    /// Asks for a name and makes a playlist of exactly `tracks`.
    pub fn save_found(&mut self, ui: &mut Ui<'_>, tracks: &[Track]) {
        let file = playlist_file(tracks);
        self.prompt(ui, "Save as playlist", "Name", "", "Save", move |model, ui, name| {
            let args = args!["undo", "--list", "--", name.as_str()];
            let read = move |client: &dyn Client| client.command(&args)?.data::<Value>();
            let file = file.clone();
            model.shared.editing = true;
            model.shared.call(ui, read, move |model, ui, result| {
                model.shared.editing = false;
                match result {
                    Ok(found) => {
                        let name = found["playlist"].as_str().map_or(name, str::to_owned);
                        model.shared.close_prompt(ui);
                        model.shared.save_as(ui, file, name);
                    }
                    Err(error) => model.shared.error = Some(error.into()),
                }
            });
        });
    }

    /// `name` is as musicctl writes it: a playlist that has it is only replaced when the user agrees.
    fn save_as(&mut self, ui: &mut Ui<'_>, file: String, name: String) {
        if !self.has(&Source::Playlist(name.clone())) {
            self.import_tracks(ui, &file, &name);
            return;
        }
        let text = "A playlist of this name is there already. Its songs are replaced. \
                    Its “More” menu can undo it.";
        self.ask(ui, format!("Replace {name}?"), text, "Replace", move |model, ui| {
            model.shared.import_tracks(ui, &file, &name);
        });
    }

    fn import_tracks(&mut self, ui: &Ui<'_>, text: &str, name: &str) {
        let Some(file) = self.write_list(text, "jspf") else { return };
        let args = args!["import", "--replace", format!("--playlist={name}"), "--", file.to_string_lossy()];
        let name = name.to_owned();
        let told = args.clone();
        self.start(ui, format!("Save {name}"), args, move |model, ui, result| {
            model.shared.lists_of_songs.settle(&told, &result);
            report_saved(model, ui, &name, result);
        });
    }
}

/// Whether `query` only picks tracks, and picks the same ones again.
fn repeats(client: &dyn Client, query: &str) -> bool {
    let tree = client.command(&args!["query", "--explain", "--", query]).and_then(|e| e.data::<Value>());
    let Ok(tree) = tree else { return false };
    let [statement] = tree["statements"].as_array().map_or(&[][..], Vec::as_slice) else { return false };
    let mut stages = statement["stages"].as_array().into_iter().flatten().peekable();
    stages.peek().is_some()
        && stages.all(|stage| {
            let changes = ["random", "recommend", "remote"].iter().any(|name| stage["stage"] == *name);
            stage["kind"] != "action" && !changes && stage["args"]["merge"] != true
        })
}

/// `tracks` as a JSPF playlist: it keeps order and repetitions, and links of songs that are not here.
///
/// musicctl decodes a file name twice.
fn playlist_file(tracks: &[Track]) -> String {
    let track = |track: &Track| {
        let file = track.file.replace('%', "%2525");
        let location = if file.is_empty() { &track.url } else { &file };
        json!({"location": [location], "title": track.title, "creator": track.artist,
               "duration": u64::from(track.duration) * 1000})
    };
    json!({"playlist": {"title": "", "track": tracks.iter().map(track).collect::<Vec<_>>()}}).to_string()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn files_are_named_so_that_musicctl_finds_them() {
        let here = Track { file: "100%.mp3".into(), title: "T".into(), duration: 2, ..Track::default() };
        let there = Track { url: "https://x/y".into(), ..Track::default() };
        let file: Value = serde_json::from_str(&playlist_file(&[here, there])).unwrap();
        let tracks = &file["playlist"]["track"];
        assert_eq!(
            (&tracks[0]["location"][0], &tracks[0]["duration"]),
            (&"100%2525.mp3".into(), &2000.into())
        );
        assert_eq!(tracks[1]["location"][0], "https://x/y");
    }
}
