//! What is read for the covers: where they are, what the lists have, and the pictures.

use std::collections::{HashMap, HashSet};
use std::path::PathBuf;
use std::sync::Arc;

use cpui::Ui;
use serde::Deserialize;

use super::{Answer, Covers, Key, Labels};
use crate::args;
use crate::state::client::Client;
use crate::state::picture::read_picture;
use crate::state::shared::Shared;

/// Most files in one `cover` command. All of them wait for its slowest one: reading a song for the first time
/// takes up to half a second on a hard disk.
const BATCH: usize = 8;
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
    Ok(client.command(&[args!["cover", "--"], files].concat())?.data_or_problem()?)
}

impl Covers {
    /// Reads all that the last frame missed, and waits for it: for a picture that is drawn once, off the
    /// window's thread. Returns whether there was anything.
    ///
    /// What was found stays there, as a frame asks for the same one several times.
    pub fn read_missing(&mut self, client: &dyn Client) -> Result<bool, String> {
        self.frame += 1;
        let (files, keys) =
            (std::mem::take(&mut self.wanted_files), std::mem::take(&mut self.wanted_pictures));
        let missed = !files.is_empty() || !keys.is_empty();
        let found: HashMap<_, _> = if files.is_empty() {
            HashMap::new()
        } else {
            ask(client, files.clone())?.into_iter().map(|row| (row.file, row.cover)).collect()
        };
        for file in files {
            let value = found.get(&file).cloned().flatten().map(Arc::from);
            self.files.insert(file, Answer { value, library: self.library });
        }
        self.readers += 1;
        self.receive(keys.into_iter().map(|key| (key.clone(), read_picture(&key.0, key.1))).collect());
        Ok(missed)
    }
}

impl Shared {
    /// Starts to read what the last frame missed. Call it once in each frame.
    pub fn load_covers(&mut self, ui: &Ui<'_>) {
        self.covers.frame += 1;
        self.ask_for_files(ui);
        self.read_labels(ui);
        self.read_pictures(ui);
    }

    /// Asks where the covers of songs are.
    ///
    /// When they cannot be read it is as if there were none, until the library changes or musicctl is back.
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

    /// The top rows come first. The same one may be on screen twice.
    fn read_pictures(&mut self, ui: &Ui<'_>) {
        let mut pictures = std::mem::take(&mut self.covers.wanted_pictures);
        pictures.retain(|key| !self.covers.reading.contains(key));
        pictures.reverse();
        while self.covers.readers < READERS && !pictures.is_empty() {
            let mut batch = Vec::new();
            while batch.len() < READS
                && let Some(key) = pictures.pop()
            {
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
