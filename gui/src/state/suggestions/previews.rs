//! Listening to a song before it is downloaded.

use cpui::Ui;

use super::{Suggestion, Suggestions};
use crate::args;
use crate::nav::Command;
use crate::state::envelope::Envelope;
use crate::state::jobs::CANCELLED;
use crate::state::message::message;
use crate::state::model::Model;
use crate::state::shared::Shared;

impl Suggestions {
    /// Streams the song at `url`, which is called `label` and need not be a suggestion.
    pub fn listen(&mut self, ui: &Ui<'_>, shared: &mut Shared, url: &str, label: &str) {
        self.cancel(ui, shared);
        self.stream(ui, shared, format!("Preview {label}"), vec![url.to_owned()], 0);
    }

    /// Streams the song at `url`; Next and Previous go to the other suggestions, if it is one.
    pub fn preview(&mut self, ui: &Ui<'_>, shared: &mut Shared, url: &str) {
        self.cancel(ui, shared);
        let songs = self
            .songs()
            .iter()
            .filter(|song| song.url == url || (song.file.is_none() && !self.blocked.contains_key(&song.url)));
        let urls: Vec<_> = songs.map(|song| song.url.clone()).collect();
        let Some(start) = urls.iter().position(|it| it == url) else {
            return self.stream(ui, shared, "Preview a song".into(), args![url], 0);
        };
        let title =
            self.get(url).map_or_else(|| "Preview".into(), |song| format!("Preview {}", song.label()));
        self.stream(ui, shared, title, urls, start);
    }

    /// Streams `urls`, beginning with the one at `start`.
    fn stream(&mut self, ui: &Ui<'_>, shared: &mut Shared, title: String, urls: Vec<String>, start: usize) {
        let (url, wanted) = (urls[start].clone(), urls[start].clone());
        let args = [args!["play", "--background", format!("--start={}", start + 1), "--url"], urls].concat();
        let number =
            shared.start(ui, title, args, move |model, ui, result| model.previewed(ui, &wanted, result));
        self.loading = Some((url, number));
    }

    /// Gives up the preview that is loading. What played before was not touched yet.
    pub fn cancel(&mut self, ui: &Ui<'_>, shared: &mut Shared) {
        if let Some((_, number)) = self.loading.take() {
            shared.cancel(ui, number);
        }
    }

    /// The first song after `url` that may have a preview.
    fn after(&self, url: &str) -> Option<&Suggestion> {
        let behind = self.songs().iter().skip_while(|song| song.url != url).skip(1);
        behind.into_iter().find(|song| song.file.is_none() && !self.blocked.contains_key(&song.url))
    }

    /// Previews the song after the one that could not be played.
    pub fn preview_next(&mut self, ui: &Ui<'_>, shared: &mut Shared) {
        let Some(failed) = self.failed.take() else { return };
        if let Some(url) = self.after(&failed).map(|song| song.url.clone()) {
            self.preview(ui, shared, &url);
        }
    }
}

impl Model {
    /// The preview of `url` plays, or could not begin. Another one may have been asked for since.
    fn previewed(&mut self, ui: &mut Ui<'_>, url: &str, result: Result<Envelope, String>) {
        let waits = self.preview_waits(ui, url, &result);
        let suggestions = &mut self.suggestions;
        if suggestions.loading.as_ref().is_some_and(|(loading, _)| loading == url) {
            suggestions.loading = None;
        }
        let failed = match result {
            Ok(envelope) if envelope.ok => {
                suggestions.blocked.remove(url);
                self.shared.own_preview(envelope.started_player());
                None
            }
            _ if waits => None,
            Ok(envelope) => Some(envelope.problem().text),
            Err(error) if error == CANCELLED => None,
            Err(error) => Some(error),
        };
        if let Some(why) = failed {
            let toast = message(ui, "No preview of this song").warning().description(&why).key("preview");
            suggestions.blocked.insert(url.to_owned(), why);
            if suggestions.after(url).is_some() {
                toast.action("Try the next one", Command::NextPreview);
            }
            suggestions.failed = Some(url.to_owned());
        }
        self.shared.control(ui, args!["status"]);
    }
}
