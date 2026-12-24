//! The covers of what is on screen: asked for in batches, read and scaled off the window's thread,
//! and kept while there is room.

mod labels;
mod reading;

use std::collections::{HashMap, HashSet};
use std::path::Path;
use std::sync::Arc;

use cpui::{Bitmap, Ui};

pub use self::labels::Labels;

use super::picture::Picture;
use crate::colour::Palette;

/// Most songs whose covers are looked at for the picture of a list.
const FRONT: usize = 48;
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
    /// Files by what the songs are called, for lists that name no files.
    labels: Option<Answer<Labels>>,
    pictures: HashMap<Key, Kept>,
    /// Files that cannot be shown, until the library changes.
    broken: HashSet<Arc<Path>>,
    /// Files that musicctl had thrown away, and was asked for again.
    gone: HashSet<Arc<Path>>,
    /// What was missing in this frame.
    wanted_files: Vec<String>,
    wanted_labels: bool,
    wanted_pictures: Vec<Key>,
    /// What is being read.
    asking: bool,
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

    /// The picture at `path`.
    pub fn at(&mut self, ui: &Ui<'_>, path: &Path, side: f32) -> Art {
        self.picture(Arc::from(path), pixels(ui, side))
    }

    /// The cover of the song called `label` (`Artist - Title`).
    pub fn song(&mut self, ui: &Ui<'_>, label: &str, side: f32) -> Art {
        self.named(ui, side, |labels| labels.file(label))
    }

    /// A cover of the artist called `name`.
    pub fn artist(&mut self, ui: &Ui<'_>, name: &str, side: f32) -> Art {
        self.named(ui, side, |labels| labels.first_of(name))
    }

    /// The file of the song called `label` (`Artist - Title`), if the library has it.
    pub fn file_of(&mut self, label: &str) -> Option<String> {
        self.labels()?.file(label).map(str::to_owned)
    }

    /// Whether the library has a song of the artist called `name`.
    pub fn has_artist(&mut self, name: &str) -> bool {
        self.labels().is_some_and(|labels| labels.first_of(name).is_some())
    }

    /// The names of all songs, once they are read.
    fn labels(&mut self) -> Option<&Labels> {
        self.wanted_labels |= self.labels.as_ref().is_none_or(|known| known.library != self.library);
        self.labels.as_ref().map(|known| &known.value)
    }

    fn named(&mut self, ui: &Ui<'_>, side: f32, find: impl Fn(&Labels) -> Option<&str>) -> Art {
        let Some(labels) = self.labels() else { return Art::Waiting };
        match find(labels).map(str::to_owned) {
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
        for file in files.take(FRONT) {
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

    /// The first cover of `files`, the first ones of a playlist.
    pub fn playlist(&mut self, ui: &Ui<'_>, files: &[String], side: f32) -> Art {
        match self.several(ui, files.iter().map(String::as_str), 1, side) {
            None => Art::Waiting,
            Some(art) => art.into_iter().next().unwrap_or(Art::None),
        }
    }

    /// The covers of `files` for a picture of them all, `side` wide: four, or one that fills it.
    /// `None` until enough is known.
    ///
    /// One cover alone fills the whole square.
    pub fn mosaic<'a>(
        &mut self,
        ui: &Ui<'_>,
        files: impl Iterator<Item = &'a str> + Clone,
        side: f32,
    ) -> Option<Vec<Art>> {
        let art = self.several(ui, files.clone(), 4, side / 2.0)?;
        if art.len() < 4 { self.several(ui, files, 1, side) } else { Some(art) }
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

#[cfg(test)]
impl Covers {
    /// The cover of `file` if it was asked for.
    pub fn known(&self, file: &str) -> Option<Option<Arc<Path>>> {
        self.files.get(file).map(|answer| answer.value.clone())
    }

    /// Whether something that the last frame missed is on its way: which songs have which names, where
    /// their covers are, or the pictures.
    pub fn is_loading(&self) -> bool {
        self.asking || self.naming || self.readers > 0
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
