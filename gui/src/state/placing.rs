//! The question at which place of a playlist songs go.

use cpui::Ui;

use super::client::Client;
use super::library::{Source, Track};
use super::loaded::Loaded;
use super::model::Model;
use super::picked::Picked;
use super::playlists::Target;
use super::problem::Problem;
use super::selection::Selected;
use super::shared::Shared;
use crate::args;
use crate::text::count_tracks;

/// The dialog that asks.
pub const PLACE: &str = "place";

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum At {
    #[default]
    Top,
    Bottom,
    /// Behind the song that is chosen.
    Behind,
}

/// The songs that it is about.
#[derive(Clone, Debug)]
pub enum Placed {
    Added(Picked),
    /// Out of this playlist.
    Moved(String, Selected),
}

/// What is asked, and what was chosen so far.
#[derive(Default)]
pub struct Placing {
    what: Option<Placed>,
    /// The playlist that they go to.
    pub into: String,
    pub at: At,
    /// The place of a song in it, from 1; 0 while none is chosen.
    pub behind: usize,
    /// Its songs by their places.
    pub songs: Loaded<Vec<(usize, String)>>,
    /// The playlist that `songs` are of.
    read: String,
}

impl Placing {
    /// The playlist that the songs leave.
    pub fn leaves(&self) -> Option<&str> {
        match &self.what {
            Some(Placed::Moved(from, _)) => Some(from),
            _ => None,
        }
    }

    /// What people call the songs.
    pub fn name(&self) -> String {
        match &self.what {
            Some(Placed::Added(picked)) if picked.songs.len() == 1 => format!("“{}”", picked.name()),
            Some(Placed::Added(picked)) => picked.name(),
            Some(Placed::Moved(_, entries)) => count_tracks(entries.len()),
            None => String::new(),
        }
    }

    /// As `--at` has it; `None` while the song is missing.
    pub fn position(&self) -> Option<String> {
        match self.at {
            At::Top => Some("start".into()),
            At::Bottom => Some("end".into()),
            At::Behind => (self.behind > 0).then(|| (self.behind + 1).to_string()),
        }
    }

    /// Reads the songs of the playlist once it is another one. For every frame in which the dialog is open.
    pub fn follow(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if self.read == self.into {
            return;
        }
        self.read.clone_from(&self.into);
        self.behind = 0;
        self.songs.clear();
        if shared.has(&Source::Playlist(self.into.clone())) {
            let name = self.into.clone();
            shared.load(ui, &mut self.songs, |model| &mut model.forms.place.songs, move |c| places(c, &name));
        }
    }
}

/// The songs of the playlist `name`, as people find them.
fn places(client: &dyn Client, name: &str) -> Result<Vec<(usize, String)>, Problem> {
    let entries: Vec<Track> = client.command(&args!["list", "--", name])?.data_or_problem()?;
    Ok(entries.into_iter().map(|track| (track.index, format!("{}. {}", track.index, track.label))).collect())
}

impl Model {
    /// Asks where these songs go; `into` may be empty while no playlist is chosen.
    pub fn ask_place(&mut self, ui: &mut Ui<'_>, what: Placed, into: String) {
        let mut songs = std::mem::take(&mut self.forms.place.songs);
        songs.clear();
        self.forms.place = Placing { what: Some(what), into, songs, ..Placing::default() };
        ui.open_dialog(PLACE);
    }

    /// Does what was chosen. The dialog closes once that is done.
    pub fn put_in_place(&mut self, ui: &mut Ui<'_>) {
        let form = &self.forms.place;
        let (Some(what), at, into) = (&form.what, form.position(), form.into.trim()) else { return };
        match what {
            Placed::Added(picked) => picked.add_to(ui, &mut self.shared, into, at.as_deref()),
            Placed::Moved(from, entries) => {
                let target = Target::Existing(into.to_owned());
                self.browse.move_into(ui, &mut self.shared, (from, entries), target, at);
            }
        }
        self.shared.close_when_done(PLACE);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_place_behind_a_song_is_the_next_one() {
        let at = |at, behind| Placing { at, behind, ..Placing::default() }.position();
        assert_eq!([at(At::Top, 3), at(At::Bottom, 3)], [Some("start".into()), Some("end".into())]);
        assert_eq!([at(At::Behind, 3), at(At::Behind, 0)], [Some("4".into()), None]);
    }
}
