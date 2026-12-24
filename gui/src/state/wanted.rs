//! Music that did not play as a program was missing: it is kept, to play once that is installed.

use cpui::Ui;

use super::envelope::Envelope;
use super::model::Model;
use super::problem::{Action, Problem};
use super::setup::Setup;
use crate::nav::Page;

/// Music that somebody chose on `page`.
pub struct Wanted {
    page: Page,
    music: Music,
}

pub enum Music {
    /// What this command line plays.
    Library(Vec<String>),
    /// The song with this address: a suggestion, or a result to choose from.
    Preview(String),
}

impl Setup {
    /// Whether what was to play can be played now.
    pub fn can_play_wanted(&self) -> bool {
        let (Some(wanted), Some(found)) = (&self.wanted, &self.now.value) else { return false };
        let needed = match wanted.music {
            Music::Library(_) => &["mpv"][..],
            Music::Preview(_) => &["mpv", "yt-dlp"],
        };
        needed.iter().all(|name| found.programs.iter().any(|program| program.name == *name && program.found))
    }
}

impl Model {
    /// Says why `music` does not play, and keeps it if a program is missing.
    pub fn cannot_play(&mut self, why: Problem, music: Music) {
        if why.action == Action::InstallPrograms {
            self.setup.wanted = Some(Wanted { page: self.page, music });
        }
        self.shared.error = Some(why);
    }

    /// Whether the preview of `url` failed for a missing program, which says nothing about the song.
    pub fn preview_waits(&mut self, url: &str, result: &Result<Envelope, String>) -> bool {
        let problem = result.as_ref().ok().filter(|envelope| !envelope.ok).map(Envelope::problem);
        let Some(why) = problem.filter(|why| why.action == Action::InstallPrograms) else { return false };
        self.cannot_play(why, Music::Preview(url.to_owned()));
        true
    }

    /// Goes back to where the music was chosen, and plays it.
    pub fn play_wanted(&mut self, ui: &Ui<'_>) {
        let Some(Wanted { page, music }) = self.setup.wanted.take() else { return };
        self.page = page;
        match music {
            Music::Library(args) => self.shared.play(ui, args),
            Music::Preview(url) => self.suggestions.preview(ui, &mut self.shared, &url),
        }
    }
}
