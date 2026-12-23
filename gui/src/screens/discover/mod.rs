//! New music. One module per tab.

mod add;
pub(super) mod daily;
mod recommend;

use cpui::Ui;

use self::add::Add;
use self::recommend::Recommend;
use crate::components::header::header;
use crate::state::client::Playback;
use crate::state::daily::Daily;
use crate::state::shared::Shared;
use crate::state::suggestions::Suggestions;

#[derive(Default)]
pub struct Discover {
    tab: Tab,
    recommend: Recommend,
    add: Add,
}

#[derive(Clone, Copy, Default, PartialEq)]
enum Tab {
    #[default]
    Recommend,
    Daily,
    Add,
}

/// What this screen shows and changes, besides what it keeps itself.
pub struct Found<'a> {
    pub suggestions: &'a mut Suggestions,
    pub daily: &'a mut Daily,
    /// What the player does.
    pub now: &'a Playback,
}

impl Discover {
    /// Shows where a song can be downloaded, with `words` for it filled in.
    pub fn look_for(&mut self, words: String) {
        self.tab = Tab::Add;
        self.add.song = words;
    }

    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, found: Found<'_>) {
        header(ui, "Discover", "Find music you do not have yet, and download it into a playlist.");
        let tabs = [(Tab::Recommend, "Recommendations"), (Tab::Daily, "Each day"), (Tab::Add, "Add a song")];
        ui.tabs(&mut self.tab, &tabs).line();
        match self.tab {
            Tab::Recommend => {
                self.recommend.quiet = daily::today(ui, shared, found.daily);
                self.recommend.show(ui, shared, found.suggestions, found.now);
            }
            Tab::Daily => daily::show(ui, shared, found.daily),
            Tab::Add => self.add.show(ui, shared),
        }
    }
}
