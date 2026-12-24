//! Downloads of songs that were chosen from a list.

use std::io::Write;
use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};

use cpui::Ui;
use serde_json::Value;

use super::job_report::report;
use super::model::Model;
use super::shared::Shared;
use crate::args;
use crate::platform::files::create_private;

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
        let file = match temporary_file(&songs.to_string(), "json") {
            Ok(file) => file,
            Err(error) => {
                self.error = Some(format!("Cannot pass the songs to musicctl: {error}").into());
                return None;
            }
        };
        let args = args!["batch", format!("--playlist={playlist}"), "--", file.to_string_lossy()];
        let playlist = playlist.to_owned();
        Some(self.start(ui, title.clone(), args, move |model, ui, result| {
            if let Err(error) = std::fs::remove_file(&file) {
                eprintln!("musicctl-gui: {}: {error}", file.display());
            }
            then(model);
            if !result.as_ref().is_ok_and(|it| model.shared.tell_failed_rows(ui, it, &playlist)) {
                report(model, ui, &title, result);
            }
        }))
    }
}

/// A new file that only this user can read. The server has no other way to take a list.
pub(super) fn temporary_file(text: &str, kind: &str) -> std::io::Result<PathBuf> {
    static COUNT: AtomicU64 = AtomicU64::new(0);
    let number = COUNT.fetch_add(1, Ordering::Relaxed);
    let path = std::env::temp_dir().join(format!("musicctl-gui-{}-{number}.{kind}", std::process::id()));
    let mut file = create_private(&path)?;
    file.write_all(text.as_bytes())?;
    Ok(path)
}
