//! What the user likes: chosen in the guide, saved at once, and where recommendations start.

use cpui::Ui;
use serde::Deserialize;

use super::loaded::{Answer, answer};
use super::model::Model;
use super::setup::Found;
use crate::args;

/// The name of the job that asks YouTube Music for artists.
pub const FIND_ARTIST: &str = "Look for an artist";

#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct Taste {
    pub genres: Vec<String>,
    pub artists: Vec<String>,
    /// To choose from, those of the library first.
    pub known_genres: Vec<String>,
    pub known_artists: Vec<String>,
}

impl Taste {
    pub fn is_empty(&self) -> bool {
        self.genres.is_empty() && self.artists.is_empty()
    }

    /// The options of `musicctl setup` for it. One without a name empties the list.
    fn options(&self) -> Vec<String> {
        let each = |option: &str, names: &[String]| match names {
            [] => vec![option.to_owned()],
            names => names.iter().map(|name| format!("{option}={name}")).collect(),
        };
        [each("--genres", &self.genres), each("--artists", &self.artists)].concat()
    }
}

/// Puts an artist in, spelled as one of the `known` if it is one. One that is in already stays.
pub fn add_artist(taste: &mut Taste, name: &str, known: &[String]) {
    let same = |it: &&String| it.to_lowercase() == name.to_lowercase();
    if !taste.artists.iter().any(|it| same(&it)) {
        let known = taste.known_artists.iter().chain(known).find(same);
        taste.artists.push(known.map_or_else(|| name.to_owned(), String::clone));
    }
}

/// Takes `name` out of `names`, or puts it in.
pub fn toggle(names: &mut Vec<String>, name: String) {
    match names.iter().position(|it| *it == name) {
        Some(at) => drop(names.remove(at)),
        None => names.push(name),
    }
}

/// What is chosen and typed on the page about it.
#[derive(Default)]
pub struct Liking {
    /// What is shown until musicctl has saved it.
    wanted: Option<Taste>,
    saving: bool,
    /// The name of an artist.
    pub typed: String,
    /// The artists that YouTube Music has for a name.
    pub found: Option<Vec<String>>,
}

impl Liking {
    /// What is chosen now, when musicctl knows `saved`.
    pub fn now(&self, saved: &Taste) -> Taste {
        self.wanted.as_ref().unwrap_or(saved).clone()
    }
}

impl Model {
    /// Changes what the user likes, and saves it.
    pub fn like(&mut self, ui: &Ui<'_>, change: impl FnOnce(&mut Taste)) {
        let Some(found) = &self.setup.now.value else { return };
        let mut taste = self.setup.liking.now(&found.taste);
        change(&mut taste);
        self.setup.liking.wanted = Some(taste);
        self.save_taste(ui);
    }

    /// One at a time: the last click counts, whatever takes how long.
    fn save_taste(&mut self, ui: &Ui<'_>) {
        let liking = &mut self.setup.liking;
        let Some(wanted) = liking.wanted.clone().filter(|_| !liking.saving) else { return };
        liking.saving = true;
        let args = [args!["setup"], wanted.options()].concat();
        self.shared.call(
            ui,
            move |client| answer(client.command(&args)),
            move |model, ui, Answer { value, error, .. }: Answer<Found>| {
                let liking = &mut model.setup.liking;
                liking.saving = false;
                if liking.wanted.as_ref() == Some(&wanted) || error.is_some() {
                    liking.wanted = None;
                }
                if let Some(found) = value {
                    model.setup.now.value = Some(found);
                }
                model.shared.error = error.or(model.shared.error.take());
                model.save_taste(ui);
                model.config_changed();
                model.home.reload();
            },
        );
    }

    /// Asks YouTube Music for the artists with the name that is typed.
    pub fn find_artist(&mut self, ui: &Ui<'_>) {
        let args = args!["setup", format!("--find-artist={}", self.setup.liking.typed.trim())];
        self.shared.start(ui, FIND_ARTIST, args, |model, ui, result| {
            match answer::<Found>(result.clone()).value.and_then(|found| found.found_artists) {
                Some(names) => model.setup.liking.found = Some(names),
                None => super::job_report::report(model, ui, FIND_ARTIST, result),
            }
        });
    }
}
