//! New music. One module per tab.

mod add;
mod recommend;

use cpui::Ui;

use self::add::Add;
use self::recommend::Recommend;
use crate::components::header::header;
use crate::state::loaded::Loaded;
use crate::state::recommendations::Recommendations;
use crate::state::shared::Shared;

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
    Add,
}

impl Discover {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, found: &mut Loaded<Recommendations>) {
        header(ui, "Discover", "Find music you do not have yet, and download it into a playlist.");
        ui.tabs(&mut self.tab, &[(Tab::Recommend, "Recommendations"), (Tab::Add, "Add a song")]).line();
        match self.tab {
            Tab::Recommend => self.recommend.show(ui, shared, found),
            Tab::Add => self.add.show(ui, shared),
        }
    }
}
