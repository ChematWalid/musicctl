//! The covers of what is on screen: asked for in batches, read and scaled off the window's thread,
//! and kept while there is room.

use std::collections::{HashMap, HashSet};
use std::path::{Path, PathBuf};
use std::sync::Arc;

use cpui::{Bitmap, Ui};
use serde::Deserialize;

use super::client::Client;
use super::library::{self, Source};
use super::picture::{Picture, read_picture};
use super::pipeline::quote;
use super::shared::Shared;
use crate::args;
use crate::colour::Palette;

/// Most files in one `cover` command, and most playlists looked into at once.
const BATCH: usize = 100;
const PLAYLISTS: usize = 12;
/// Tracks at the start of a playlist whose covers stand for it.
const FRONT: usize = 12;
/// Pictures read by one thread before it shows them, and threads at once: what is asked for while
/// they are busy waits, and is forgotten if it is scrolled out of view until then.
const READS: usize = 6;
const READERS: usize = 2;
/// Memory for pictures, in bytes. Those on screen are kept whatever they take.
const ROOM: usize = 48 << 20;

/// A picture file, and the pixels of a side that it is scaled to.
type Key = (Arc<Path>, u32);

/// What there is to show for a track.
#[derive(Clone, Debug, PartialEq)]
pub enum Art {
    /// Not known yet.
    Waiting,
    /// There is no cover, or it cannot be read.
    None,
    Picture(Bitmap),
}

#[derive(Default)]
pub struct Covers {
    /// By name in the library. Old answers are shown until there are new ones.
    files: HashMap<String, Answer<Option<Arc<Path>>>>,
    /// The first files of playlists, by name.
    playlists: HashMap<String, Answer<Vec<String>>>,
    /// Files by what the songs are called, for lists that name no files.
    labels: Option<Answer<Labels>>,
    pictures: HashMap<Key, Kept>,
    /// Files that cannot be shown, until the library changes.
    broken: HashSet<Arc<Path>>,
    /// Files that musicctl had thrown away, and was asked for again.
    gone: HashSet<Arc<Path>>,
    /// What was missing in this frame.
    wanted_files: Vec<String>,
    wanted_playlists: Vec<String>,
    wanted_labels: bool,
    wanted_pictures: Vec<Key>,
    /// What is being read.
    asking: bool,
    looking: bool,
    naming: bool,
    reading: HashSet<Key>,
    readers: usize,
    /// Counts the changes of the library, and the frames.
    library: u64,
    frame: u64,
}

struct Answer<T> {
    value: T,
    /// `Covers::library` when it was asked for.
    library: u64,
}

/// The files of the library by what their songs are called.
#[derive(Default)]
pub struct Labels {
    by_label: HashMap<String, String>,
    /// The first song of each artist.
    by_artist: HashMap<String, String>,
}

impl Labels {
    pub fn read(client: &dyn Client) -> Result<Labels, String> {
        let mut labels = Labels::default();
        for track in library::tracks(client, &Source::Library, "")? {
            let names = [track.label, format!("{} - {}", track.artist, track.title)];
            for name in names {
                labels.by_label.entry(name.to_lowercase()).or_insert_with(|| track.file.clone());
            }
            labels.by_artist.entry(track.artist.to_lowercase()).or_insert(track.file);
        }
        Ok(labels)
    }

    /// The file of `Artist - Title`.
    pub fn file(&self, label: &str) -> Option<&str> {
        self.by_label.get(&label.to_lowercase()).map(String::as_str)
    }
}

struct Kept {
    picture: Picture,
    /// The last frame that showed it.
    used: u64,
}

impl Covers {
    /// The cover of the track `file`, `side` logical pixels wide and high.
    pub fn track(&mut self, ui: &Ui<'_>, file: &str, side: f32) -> Art {
        match self.path(file) {
            None => Art::Waiting,
            Some(None) => Art::None,
            Some(Some(path)) => self.picture(path, pixels(ui, side)),
        }
    }

    /// The cover of the song called `label` (`Artist - Title`).
    pub fn song(&mut self, ui: &Ui<'_>, label: &str, side: f32) -> Art {
        self.named(ui, side, |labels| labels.file(label))
    }

    /// A cover of the artist called `name`.
    pub fn artist(&mut self, ui: &Ui<'_>, name: &str, side: f32) -> Art {
        self.named(ui, side, |labels| labels.by_artist.get(&name.to_lowercase()).map(String::as_str))
    }

    fn named(&mut self, ui: &Ui<'_>, side: f32, find: impl Fn(&Labels) -> Option<&str>) -> Art {
        self.wanted_labels |= self.labels.as_ref().is_none_or(|known| known.library != self.library);
        let Some(labels) = &self.labels else { return Art::Waiting };
        match find(&labels.value).map(str::to_owned) {
            Some(file) => self.track(ui, &file, side),
            None => Art::None,
        }
    }

    /// Up to `count` different covers of `files`, for the picture of them all. `None` until enough
    /// is known.
    pub fn several<'a>(
        &mut self,
        ui: &Ui<'_>,
        files: impl Iterator<Item = &'a str>,
        count: usize,
        side: f32,
    ) -> Option<Vec<Art>> {
        let (mut paths, mut known) = (Vec::new(), true);
        for file in files.take(4 * FRONT) {
            match self.path(file) {
                Some(Some(path)) if !paths.contains(&path) => paths.push(path),
                Some(_) => {}
                None => known = false,
            }
            if paths.len() == count {
                break;
            }
        }
        if !known && paths.len() < count {
            return None;
        }
        Some(paths.into_iter().map(|path| self.picture(path, pixels(ui, side))).collect())
    }

    /// The first cover in the playlist `name`.
    pub fn playlist(&mut self, ui: &Ui<'_>, name: &str, side: f32) -> Art {
        let known = self.playlists.get(name);
        if known.is_none_or(|known| known.library != self.library) {
            self.wanted_playlists.push(name.to_owned());
        }
        let Some(files) = known.map(|known| known.value.clone()) else { return Art::Waiting };
        match self.several(ui, files.iter().map(String::as_str), 1, side) {
            None => Art::Waiting,
            Some(art) => art.into_iter().next().unwrap_or(Art::None),
        }
    }

    /// The colours of the cover of `file`, once it was shown: `None` until then, `Some(None)` when
    /// it has none.
    pub fn palette(&mut self, file: &str) -> Option<Option<Palette>> {
        let Some(path) = self.path(file)? else { return Some(None) };
        if self.broken.contains(&path) {
            return Some(None);
        }
        let mut pictures = self.pictures.iter().filter(|((of, _), _)| *of == path);
        pictures.next().map(|(_, kept)| kept.picture.palette)
    }

    /// The tracks or their files may have changed: asks again for what is shown.
    pub fn forget(&mut self) {
        self.library += 1;
        self.broken.clear();
        self.gone.clear();
    }

    /// Where the cover of `file` is; `None` while that is not known.
    fn path(&mut self, file: &str) -> Option<Option<Arc<Path>>> {
        let known = self.files.get(file);
        if known.is_none_or(|known| known.library != self.library) {
            self.wanted_files.push(file.to_owned());
        }
        known.map(|known| known.value.clone())
    }

    fn picture(&mut self, path: Arc<Path>, side: u32) -> Art {
        if self.broken.contains(&path) {
            return Art::None;
        }
        let key = (path, side);
        if let Some(kept) = self.pictures.get_mut(&key) {
            kept.used = self.frame;
            return Art::Picture(kept.picture.bitmap.clone());
        }
        self.wanted_pictures.push(key);
        Art::Waiting
    }

    /// Drops what was not shown for longest until the rest fits.
    fn make_room(&mut self, room: usize) {
        let mut size: usize = self.pictures.values().map(|kept| kept.picture.bitmap.rgba().len()).sum();
        if size <= room {
            return;
        }
        let mut old: Vec<_> = self.pictures.iter().map(|(key, kept)| (kept.used, key.clone())).collect();
        old.sort_unstable_by_key(|&(used, _)| used);
        for (used, key) in old {
            if size <= room || used + 1 >= self.frame {
                break;
            }
            size -= self.pictures.remove(&key).map_or(0, |kept| kept.picture.bitmap.rgba().len());
        }
    }

    fn receive(&mut self, pictures: Vec<(Key, Result<Picture, String>)>) {
        self.readers -= 1;
        for (key, picture) in pictures {
            self.reading.remove(&key);
            match picture {
                Ok(picture) => drop(self.pictures.insert(key, Kept { picture, used: self.frame })),
                Err(_) if !key.0.exists() && self.gone.insert(key.0.clone()) => {
                    self.files.retain(|_, known| known.value.as_ref() != Some(&key.0));
                }
                Err(why) => {
                    eprintln!("musicctl-gui: {}: {why}", key.0.display());
                    self.broken.insert(key.0);
                }
            }
        }
        self.make_room(ROOM);
    }
}

/// Physical pixels of `side` logical ones.
fn pixels(ui: &Ui<'_>, side: f32) -> u32 {
    (side * ui.scale_factor()).round().max(1.0) as u32
}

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
        let covers = &mut self.covers;
        covers.frame += 1;
        let library = covers.library;
        let mut files = std::mem::take(&mut covers.wanted_files);
        let playlists = std::mem::take(&mut covers.wanted_playlists);
        let mut pictures = std::mem::take(&mut covers.wanted_pictures);
        if !covers.asking && !files.is_empty() {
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
        let covers = &mut self.covers;
        if !covers.looking && !playlists.is_empty() {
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
        if std::mem::take(&mut self.covers.wanted_labels) && !self.covers.naming {
            self.covers.naming = true;
            self.call(ui, Labels::read, move |model, _, labels| {
                let value = labels.unwrap_or_else(|why| {
                    eprintln!("musicctl-gui: no covers by name: {why}");
                    Labels::default()
                });
                model.shared.covers.naming = false;
                model.shared.covers.labels = Some(Answer { value, library });
            });
        }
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

#[cfg(test)]
impl Covers {
    /// The cover of `file` if it was asked for.
    pub fn known(&self, file: &str) -> Option<Option<Arc<Path>>> {
        self.files.get(file).map(|answer| answer.value.clone())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn what_was_not_shown_for_longest_makes_room() {
        let mut covers = Covers { frame: 10, ..Covers::default() };
        let key = |side| (Arc::from(Path::new("cover")), side);
        for (side, used) in [(10, 3), (11, 1), (12, 10), (13, 2)] {
            let bitmap = Bitmap::from_rgba(10, 10, vec![0; 400]).unwrap();
            covers.pictures.insert(key(side), Kept { picture: Picture { bitmap, palette: None }, used });
        }
        covers.make_room(1600);
        assert_eq!(covers.pictures.len(), 4);
        covers.make_room(1000);
        assert!(covers.pictures.contains_key(&key(10)) && covers.pictures.contains_key(&key(12)));
        covers.make_room(0);
        assert!(covers.pictures.keys().eq([&key(12)]), "those on screen stay");
    }

    #[test]
    fn a_cover_that_was_thrown_away_is_asked_for_again_once() {
        let mut covers = Covers { readers: 2, ..Covers::default() };
        let path: Arc<Path> = Arc::from(Path::new("/nonexistent/cover.jpg"));
        for again in [true, false] {
            let answer = Answer { value: Some(path.clone()), library: 0 };
            covers.files.insert("song.mp3".into(), answer);
            covers.receive(vec![((path.clone(), 40), Err("no such file".into()))]);
            assert_eq!(covers.known("song.mp3").is_none(), again);
        }
        assert!(covers.broken.contains(&path));
    }
}
