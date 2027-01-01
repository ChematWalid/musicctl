//! New music. One module per tab.

mod add;
mod asked;
pub(super) mod daily;
mod found_table;
mod recommend;

use cpui::Ui;

use self::add::Add;
pub use self::asked::on_suggestion;
use self::recommend::Recommend;
use crate::components::header::header;
use crate::screens::refused::Listening;
use crate::state::asked::Wish;
use crate::state::client::Playback;
use crate::state::daily::Daily;
use crate::state::playlists::rename;
use crate::state::shared::Shared;
use crate::state::suggestions::Suggestions;
use crate::state::tabs::DiscoverTab as Tab;
use crate::theme::space;

#[derive(Default)]
pub struct Discover {
    recommend: Recommend,
    add: Add,
}

/// What this screen shows and changes, besides what it keeps itself.
pub struct Found<'a> {
    pub suggestions: &'a mut Suggestions,
    pub daily: &'a mut Daily,
    /// What the player does.
    pub now: &'a Playback,
}

impl Discover {
    /// A playlist that may be chosen here is called `new` now.
    pub fn rename(&mut self, old: &str, new: &str) {
        let chosen = self.recommend.playlists.iter_mut().chain([&mut self.add.target]);
        rename(chosen, old, new);
    }

    /// Whether a song is typed that was not added.
    pub fn has_song(&self) -> bool {
        !self.add.song.trim().is_empty()
    }

    /// Shows where a song can be downloaded with its name filled in, or looks for what `wish` says.
    pub fn look_for(&mut self, ui: &Ui<'_>, shared: &mut Shared, suggestions: &mut Suggestions, wish: Wish) {
        shared.here.tabs.discover = Tab::Add;
        match wish {
            Wish::Song(words) if words.is_empty() => self.add.reveal = true,
            Wish::Song(words) => self.add.song = words,
            Wish::SongFor(playlist) => self.add.target = playlist,
            Wish::New | Wish::Like(_) | Wish::For(_) => {
                shared.here.tabs.discover = Tab::Recommend;
                self.recommend.look_for(ui, shared, suggestions, wish);
            }
        }
    }

    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, found: Found<'_>) {
        header(
            ui,
            shared.here.back.as_deref(),
            "Discover",
            "Find music you do not have yet, and download it into a playlist.",
        );
        let tabs = [(Tab::Recommend, "Recommendations"), (Tab::Daily, "Each day"), (Tab::Add, "Add a song")];
        ui.tabs(&mut shared.here.tabs.discover, &tabs).line();
        match shared.here.tabs.discover {
            Tab::Recommend => {
                self.recommend.quiet = daily::today(ui, shared, found.daily);
                self.recommend.show(ui, shared, found.suggestions, found.now);
            }
            Tab::Daily => daily::show(ui, shared, found.daily),
            Tab::Add => {
                let mut listening = Listening { suggestions: found.suggestions, now: found.now };
                let area = ui.scroll().fill().gap(space::PAGE);
                let (_, area) = area.children_with_response(|ui| self.add.show(ui, shared, &mut listening));
                shared.here.scrolled.keep(ui, &area);
            }
        }
    }
}
