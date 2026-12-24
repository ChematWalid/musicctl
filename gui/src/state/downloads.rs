//! Lists of songs for musicctl, and downloads of songs that were chosen from one.

use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::Duration;

use cpui::Ui;
use serde_json::Value;

use super::envelope::Envelope;
use super::model::Model;
use super::shared::Shared;
use crate::args;
use crate::platform::files::create_private;
use crate::text::now;

/// How long the list of a run that failed is kept, for “Try again”.
const KEPT: Duration = Duration::from_secs(30 * 24 * 60 * 60);

/// Files that only this user can read: the server has no other way to take a list.
pub struct Lists {
    folder: PathBuf,
}

impl Lists {
    /// Those in `folder`. Old ones are deleted.
    pub fn new(folder: PathBuf) -> Lists {
        for file in std::fs::read_dir(&folder).into_iter().flatten().flatten() {
            let age = file.metadata().and_then(|it| it.modified()).ok().and_then(|it| it.elapsed().ok());
            if age.is_some_and(|age| age > KEPT) {
                delete(&file.path());
            }
        }
        Lists { folder }
    }

    /// A new file with `text`; `kind` is the end of its name.
    pub(super) fn write(&self, text: &str, kind: &str) -> io::Result<PathBuf> {
        static COUNT: AtomicU64 = AtomicU64::new(0);
        let number = COUNT.fetch_add(1, Ordering::Relaxed);
        std::fs::create_dir_all(&self.folder)?;
        let name = format!("{:.0}-{}-{number}.{kind}", now(), std::process::id());
        let path = self.folder.join(name);
        create_private(&path)?.write_all(text.as_bytes())?;
        Ok(path)
    }

    /// Keeps of the list that a command with these `args` read only what it left to do, for “Try again”, and
    /// deletes it when all is done. Files of the user stay.
    pub(super) fn settle(&self, args: &[String], result: &Result<Envelope, String>) {
        let Ok(envelope) = result else { return };
        let left = envelope.data["left"].as_array().filter(|rows| !rows.is_empty());
        for file in args.iter().map(Path::new).filter(|file| file.parent() == Some(&self.folder)) {
            if let Some(rows) = left {
                replace(file, &Value::from(rows.clone()).to_string());
            } else if envelope.ok {
                delete(file);
            }
        }
    }
}

/// The file is there already, and only its user can read it.
fn replace(file: &Path, text: &str) {
    if let Err(error) = std::fs::write(file, text) {
        eprintln!("musicctl-gui: {}: {error}", file.display());
    }
}

fn delete(file: &Path) {
    if let Err(error) = std::fs::remove_file(file) {
        eprintln!("musicctl-gui: {}: {error}", file.display());
    }
}

impl Shared {
    /// Downloads `songs`, objects with `url`, `artist` and `title`, into `playlist`. The job is called
    /// `title`; `then` runs when it has ended. Returns its number.
    pub fn download_songs(
        &mut self,
        ui: &Ui<'_>,
        songs: &Value,
        playlist: &str,
        title: String,
        then: impl FnOnce(&mut Model) + Send + 'static,
    ) -> Option<u64> {
        let file = self.write_list(&songs.to_string(), "json")?;
        let args = args!["batch", format!("--playlist={playlist}"), "--", file.to_string_lossy()];
        let told = args.clone();
        Some(self.start(ui, title.clone(), args, move |model, ui, result| {
            then(model);
            model.tell(ui, &title, &told, result);
        }))
    }

    /// A file with `text`. Says so when there cannot be one.
    pub(super) fn write_list(&mut self, text: &str, kind: &str) -> Option<PathBuf> {
        let file = self.lists_of_songs.write(text, kind);
        file.inspect_err(|error| {
            self.error = Some(format!("Cannot pass the songs to musicctl: {error}").into());
        })
        .ok()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_old_lists_are_deleted() {
        let folder = std::env::temp_dir().join(format!("musicctl-gui-lists-{}", std::process::id()));
        let lists = Lists::new(folder.clone());
        let [old, new] = [(); 2].map(|()| lists.write("[]", "json").unwrap());
        let long_ago = std::time::SystemTime::now() - KEPT * 2;
        std::fs::File::options().write(true).open(&old).unwrap().set_modified(long_ago).unwrap();
        Lists::new(folder.clone());
        assert_eq!((old.exists(), new.exists()), (false, true));
        std::fs::remove_dir_all(folder).unwrap();
    }
}
