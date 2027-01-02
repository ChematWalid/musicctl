//! The songs that the user likes: a playlist, whose changes show at once.

use std::collections::{BTreeMap, HashSet};

use cpui::Ui;
use serde::Deserialize;

use super::asked::SongAction;
use super::library::Source;
use super::loaded::Loaded;
use super::message::message;
use super::model::Model;
use super::picked::{Named, Picked};
use super::problem::Problem;
use super::shared::Shared;
use super::undo::Undo;
use crate::args;

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Liked {
    /// The playlist that they are in; it may not exist yet.
    playlist: String,
    files: HashSet<String>,
}

#[derive(Default)]
pub struct Likes {
    known: Loaded<Liked>,
    /// What was asked for each file, until Tarab has done it.
    wanted: BTreeMap<String, bool>,
    /// A change runs: the next one waits, so that they are done in their order.
    busy: bool,
}

impl Likes {
    pub fn has(&self, file: &str) -> bool {
        let known = || self.known.value.as_ref().is_some_and(|liked| liked.files.contains(file));
        self.wanted.get(file).copied().unwrap_or_else(known)
    }

    /// The name of the playlist, as soon as it is known.
    pub fn playlist(&self) -> Option<&str> {
        self.known.value.as_ref().map(|liked| liked.playlist.as_str()).filter(|name| !name.is_empty())
    }

    /// Has them read again.
    pub fn reload(&mut self) {
        self.known.reload();
    }

    /// Takes the next files that are all to be liked, or all not.
    fn next(&mut self) -> Option<(Vec<String>, bool)> {
        let like = *self.wanted.values().next().filter(|_| !self.busy)?;
        self.busy = true;
        let files = self.wanted.iter().filter(|(_, wish)| **wish == like);
        Some((files.map(|(file, _)| file.clone()).collect(), like))
    }

    /// `files` were liked, or not, if it is `done`; else their hearts are as before.
    ///
    /// Something else may be wanted by the time of the answer.
    fn settle(&mut self, files: &[String], like: bool, done: bool) {
        self.busy = false;
        for file in files {
            if let Some(liked) = self.known.value.as_mut().filter(|_| done) {
                if like {
                    liked.files.insert(file.clone())
                } else {
                    liked.files.remove(file)
                };
            }
            if self.wanted.get(file) == Some(&like) {
                self.wanted.remove(file);
            }
        }
    }
}

impl Shared {
    /// Reads the liked songs, if they may have changed. For every frame.
    pub fn read_likes(&mut self, ui: &Ui<'_>) {
        if self.likes.known.is_new() && !self.likes.known.loading {
            let mut slot = std::mem::take(&mut self.likes.known);
            self.read(ui, &mut slot, |model| &mut model.shared.likes.known, args!["liked"]);
            self.likes.known = slot;
        }
    }

    /// Likes `files` of the library, or no longer.
    pub fn like(&mut self, ui: &Ui<'_>, files: Vec<String>, like: bool) {
        self.likes.wanted.extend(files.into_iter().map(|file| (file, like)));
        self.send_likes(ui);
    }

    fn send_likes(&mut self, ui: &Ui<'_>) {
        let Some((files, like)) = self.likes.next() else { return };
        let mut args = args![if like { "like" } else { "unlike" }, "--"];
        args.extend(files.iter().cloned());
        self.call(
            ui,
            move |client| {
                let envelope = client.command(&args)?;
                let warnings = envelope.meta.warnings.clone();
                Ok((envelope.data_or_problem::<Liked>()?.playlist, warnings))
            },
            move |model, ui, result| model.liked(ui, &files, like, result),
        );
    }
}

impl Model {
    /// Tarab liked `files`, or no longer, in this playlist and with these warnings; or says why not.
    ///
    /// Only when a row goes away with its like, that needs words.
    fn liked(
        &mut self,
        ui: &mut Ui<'_>,
        files: &[String],
        like: bool,
        result: Result<(String, Vec<String>), Problem>,
    ) {
        let shared = &mut self.shared;
        shared.likes.settle(files, like, result.is_ok());
        match result {
            Ok((playlist, warnings)) => {
                shared.undo = Some(Undo::Playlists(vec![playlist.clone()]));
                shared.stale = true;
                if !like && self.browse.source == Source::Playlist(playlist.clone()) {
                    shared.changed(ui, &playlist, &format!("Removed from {playlist}"));
                }
                if !warnings.is_empty() {
                    message(ui, "It may come back").warning().description(warnings.join("\n")).persistent();
                }
            }
            Err(error) => shared.error = Some(error),
        }
        shared.send_likes(ui);
    }

    /// Something asked of the song that plays, which the library has.
    pub fn on_playing(&mut self, ui: &mut Ui<'_>, action: SongAction) {
        let now = &self.player.now;
        let Some(file) = now.file.clone() else { return };
        let (artist, title) =
            (now.artist.as_deref().unwrap_or_default(), now.title.clone().unwrap_or_default());
        let label = if artist.is_empty() { title.clone() } else { format!("{artist} - {title}") };
        self.on_songs(ui, &Picked::song(Named { file, label, title }), action);
    }

    /// Likes the song that plays, or no longer. A preview is downloaded for it.
    pub fn like_playing(&mut self, ui: &mut Ui<'_>) {
        let Model { shared, player, suggestions, .. } = self;
        let now = &player.now;
        let suggested = now.url.as_ref().filter(|url| now.preview && suggestions.get(url).is_some());
        if let Some(file) = &now.file {
            let like = !shared.likes.has(file);
            shared.like(ui, vec![file.clone()], like);
        } else if let (Some(url), Some(playlist)) = (suggested, shared.likes.playlist()) {
            let (urls, playlist) = (vec![url.clone()], playlist.to_owned());
            suggestions.add(ui, shared, urls, &playlist);
        } else {
            let why = if now.has_song() { "This song is not in your library" } else { "Nothing is playing" };
            message(ui, why).key("like");
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The third one is changed again meanwhile.
    #[test]
    fn hearts_change_at_once_and_go_back_after_a_failure() {
        let mut likes = Likes::default();
        likes.known.value = Some(Liked { playlist: "Liked".into(), files: ["a".into()].into() });
        likes.wanted = [("a".into(), false), ("b".into(), true), ("c".into(), false)].into();
        assert_eq!(["a", "b", "c"].map(|file| likes.has(file)), [false, true, false]);
        let (files, like) = likes.next().unwrap();
        assert_eq!((files.join(""), like), ("ac".into(), false));
        assert!(likes.next().is_none(), "one at a time");
        likes.wanted.insert("c".into(), true);
        likes.settle(&files, like, false);
        assert_eq!(["a", "b", "c"].map(|file| likes.has(file)), [true, true, true]);
        let (files, like) = likes.next().unwrap();
        likes.settle(&files, like, true);
        assert!(likes.wanted.is_empty() && ["a", "b", "c"].iter().all(|file| likes.has(file)));
    }
}
