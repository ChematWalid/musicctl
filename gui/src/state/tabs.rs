//! Which part of each page is open: kept here, so that the way back opens it again.

use super::activity::Filter;
use crate::nav::Page;

/// What is beside the cover of the song that plays.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Beside {
    #[default]
    Lyrics,
    UpNext,
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum DiscoverTab {
    #[default]
    Recommend,
    Daily,
    Add,
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum ServicesTab {
    #[default]
    Download,
    Exchange,
    Players,
    Scrobble,
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum StatsTab {
    #[default]
    Overview,
    Habits,
    Library,
    History,
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum UpkeepTab {
    #[default]
    Tags,
    Duplicates,
    Health,
    Lyrics,
    Backup,
    Plugins,
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Tabs {
    pub beside: Beside,
    pub discover: DiscoverTab,
    pub services: ServicesTab,
    pub stats: StatsTab,
    pub upkeep: UpkeepTab,
    pub activity: Filter,
}

impl Tabs {
    /// Opens what was open on `page`; the other pages stay as they are.
    pub fn open_again(&mut self, page: Page, before: Tabs) {
        match page {
            Page::Playing => self.beside = before.beside,
            Page::Discover => self.discover = before.discover,
            Page::Services => self.services = before.services,
            Page::Stats => self.stats = before.stats,
            Page::Upkeep => self.upkeep = before.upkeep,
            Page::Activity => self.activity = before.activity,
            _ => {}
        }
    }
}
