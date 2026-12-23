//! What is read for the covers: where they are, what the lists have, and the pictures.

use std::collections::{HashMap, HashSet};
use std::path::PathBuf;
use std::sync::Arc;

use cpui::Ui;
use serde::Deserialize;

use super::{Answer, FRONT, Key, Labels};
use crate::args;
use crate::state::client::Client;
use crate::state::picture::read_picture;
use crate::state::pipeline::quote;
use crate::state::shared::Shared;

/// Most files in one `cover` command, and most playlists looked into at once.
const BATCH: usize = 100;
const PLAYLISTS: usize = 12;
/// Pictures read by one thread before it shows them, and threads at once: what is asked for while
/// they are busy waits, and is forgotten if it is scrolled out of view until then.
const READS: usize = 6;
const READERS: usize = 2;
#[derive(Deserialize)]
pub struct Row {
    pub file: String,
    #[serde(default)]
    pub cover: Option<PathBuf>,
}

/// Where the covers of `files` are.
pub fn ask(client: &dyn Client, files: Vec<String>) -> Result<Vec<Row>, String> {
    client.command(&[args!["cover", "--"], files].concat())?.data()
}

/// The first files of the playlist `name`.
fn front(client: &dyn Client, name: &str) -> Result<Vec<String>, String> {
    #[derive(Deserialize)]
    struct Found {
        tracks: Vec<Row>,
    }
    let query = format!("list -- {} | limit {FRONT}", quote(name));
    let envelope = client.command(&args!["query", "--", query])?;
    if envelope.is_empty_result() {
        return Ok(Vec::new());
    }
    Ok(envelope.data::<Found>()?.tracks.into_iter().map(|row| row.file).collect())
}

impl Shared {
    /// Starts to read what the last frame missed. Call it once in each frame.
    pub fn load_covers(&mut self, ui: &Ui<'_>) {
        self.covers.frame += 1;
        self.ask_for_files(ui);
        self.look_into_playlists(ui);
        self.read_labels(ui);
        self.read_pictures(ui);
    }

    /// Asks where the covers of songs are.
    fn ask_for_files(&mut self, ui: &Ui<'_>) {
        let covers = &mut self.covers;
        let library = covers.library;
        let mut files = std::mem::take(&mut covers.wanted_files);
        if covers.asking || files.is_empty() {
            return;
        }
        covers.asking = true;
        let mut seen = HashSet::new();
        files.retain(|file| seen.insert(file.clone()));
        files.truncate(BATCH);
        let asked = files.clone();
        self.call(
            ui,
            move |client| ask(client, files),
            move |model, _, answer| {
                let covers = &mut model.shared.covers;
                covers.asking = false;
                let mut found: HashMap<_, _> = match answer {
                    Ok(rows) => rows.into_iter().map(|row| (row.file, row.cover)).collect(),
                    Err(why) => {
                        // As if there were none, until the library changes or musicctl is back.
                        eprintln!("musicctl-gui: no covers: {why}");
                        HashMap::new()
                    }
                };
                for file in asked {
                    let value = found.remove(&file).flatten().map(Arc::from);
                    covers.files.insert(file, Answer { value, library });
                }
            },
        );
    }

    /// Reads the first songs of playlists, whose covers stand for them.
    fn look_into_playlists(&mut self, ui: &Ui<'_>) {
        let covers = &mut self.covers;
        let library = covers.library;
        let playlists = std::mem::take(&mut covers.wanted_playlists);
        if covers.looking || playlists.is_empty() {
            return;
        }
        covers.looking = true;
        let names: Vec<_> = playlists.into_iter().take(PLAYLISTS).collect();
        self.call(
            ui,
            move |client| names.into_iter().map(|name| (front(client, &name), name)).collect::<Vec<_>>(),
            move |model, _, fronts| {
                let covers = &mut model.shared.covers;
                covers.looking = false;
                for (files, name) in fronts {
                    let value = files.unwrap_or_else(|why| {
                        eprintln!("musicctl-gui: no covers of {name}: {why}");
                        Vec::new()
                    });
                    covers.playlists.insert(name, Answer { value, library });
                }
            },
        );
    }

    fn read_labels(&mut self, ui: &Ui<'_>) {
        let covers = &mut self.covers;
        let library = covers.library;
        if !std::mem::take(&mut covers.wanted_labels) || covers.naming {
            return;
        }
        covers.naming = true;
        self.call(ui, Labels::read, move |model, _, labels| {
            let value = labels.unwrap_or_else(|why| {
                eprintln!("musicctl-gui: no covers by name: {why}");
                Labels::default()
            });
            model.shared.covers.naming = false;
            model.shared.covers.labels = Some(Answer { value, library });
        });
    }

    fn read_pictures(&mut self, ui: &Ui<'_>) {
        let mut pictures = std::mem::take(&mut self.covers.wanted_pictures);
        pictures.retain(|key| !self.covers.reading.contains(key));
        pictures.reverse(); // the top rows first
        while self.covers.readers < READERS && !pictures.is_empty() {
            let mut batch = Vec::new();
            while batch.len() < READS
                && let Some(key) = pictures.pop()
            {
                // The same one may be on screen twice.
                if self.covers.reading.insert(key.clone()) {
                    batch.push(key);
                }
            }
            if batch.is_empty() {
                break;
            }
            self.covers.readers += 1;
            self.call(
                ui,
                move |_| {
                    let read = |key: Key| {
                        let picture = read_picture(&key.0, key.1);
                        (key, picture)
                    };
                    batch.into_iter().map(read).collect()
                },
                |model, _, read| model.shared.covers.receive(read),
            );
        }
    }
}
