//! Where the user was, to go back there: one history for all pages.

use std::sync::Arc;

use cpui::{Response, Ui};

use super::filter::Filter;
use super::library::{Kind, Source};
use super::model::Model;
use super::search::Asking;
use super::selection::Selected;
use super::tabs::{Beside, Tabs};
use crate::nav::Page;

/// Places that are kept.
const MOST: usize = 50;

/// How far the page is scrolled.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Scrolled {
    offset: f32,
    /// Where it is to be once its content is there.
    wanted: Option<f32>,
}

impl Scrolled {
    /// Notes how far `area`, the main one of the page, is scrolled, or scrolls it to where it was. For
    /// every frame in which its content is there.
    pub fn keep(&mut self, ui: &mut Ui<'_>, area: &Response) {
        match self.wanted.take() {
            Some(offset) => ui.set_scroll_offset(area, offset),
            None => self.offset = ui.scroll_offset(area),
        }
    }
}

/// What every page needs to know of where the user is.
#[derive(Debug, Default)]
pub struct Here {
    /// How far the page is scrolled.
    pub scrolled: Scrolled,
    /// Which part of each page is open.
    pub tabs: Tabs,
    /// What the place is called that Back leads to, if there is one.
    pub back: Option<String>,
}

/// What was chosen on the pages that have no list of songs.
#[derive(Clone, Debug, Default, PartialEq)]
struct Chosen {
    tabs: Tabs,
    /// Which playlists [`Page::Playlists`] shows.
    kind: Option<Kind>,
    name: String,
    /// What [`Page::Settings`] shows, and the words that are searched there.
    group: String,
    words: String,
    /// A rule is written in [`Page::Smart`].
    writes: bool,
}

/// A page as it was left.
#[derive(Clone, Debug, PartialEq)]
pub struct Place {
    pub page: Page,
    /// What [`Page::Tracks`] shows, and how.
    pub source: Source,
    /// The words that are searched there.
    asking: Asking,
    filter: Filter,
    selection: Arc<Selected>,
    offset: f32,
    chosen: Chosen,
}

impl Place {
    pub fn name(&self) -> String {
        match self.page {
            Page::Tracks if self.asking.typed.is_empty() => self.source.title(),
            Page::Tracks => Source::Search(self.asking.typed.clone()).title(),
            page => page.name().to_owned(),
        }
    }

    /// Whether it is the same list, however it is filtered and scrolled.
    fn is_at(&self, other: &Place) -> bool {
        self.page == other.page
            && (self.page != Page::Tracks || self.source == other.source)
            && (self.page != Page::Smart || self.chosen.writes == other.chosen.writes)
    }

    /// Whether going from one to the other changes nothing that is seen.
    fn looks_like(&self, other: &Place) -> bool {
        let beside = |place: &Place| -> Option<Beside> {
            (place.page == Page::Playing).then_some(place.chosen.tabs.beside)
        };
        self.is_at(other) && beside(self) == beside(other)
    }
}

#[derive(Debug, Default)]
pub struct Trail {
    /// The latest last.
    before: Vec<Place>,
    here: Option<Place>,
    /// The next frame is another place, also on the same page.
    steps: bool,
}

impl Trail {
    /// Something is opened in front of what is shown: Back leads there.
    pub fn step(&mut self) {
        self.steps = true;
    }

    /// Notes that the user is `here`. For every frame. Returns whether that is another place than before.
    fn follow(&mut self, here: Place) -> bool {
        let steps = std::mem::take(&mut self.steps);
        let is_left = |left: &Place| steps || !here.is_at(left);
        let left = self.here.take().filter(is_left);
        self.here = Some(here);
        let Some(left) = left else { return false };
        self.before.push(left);
        if self.before.len() > MOST {
            self.before.remove(0);
        }
        true
    }
}

impl Model {
    /// Remembers where the user is. For every frame, after it was drawn.
    pub fn follow_trail(&mut self) {
        let before = self.trail.here.as_ref().map(|place| &place.selection);
        let selection = match before.filter(|known| known.is_of(&self.browse.selection)) {
            Some(known) => known.clone(),
            None => Arc::new(Selected::of(self.browse.shown(), &self.browse.selection)),
        };
        let here = Place {
            page: self.page,
            source: self.browse.source.clone(),
            asking: self.search.asking(&self.browse),
            filter: self.browse.filter_on(),
            selection,
            offset: self.shared.here.scrolled.offset,
            chosen: self.chosen(),
        };
        if self.trail.follow(here) {
            self.shared.here.scrolled = Scrolled::default();
        }
    }

    fn chosen(&self) -> Chosen {
        let Model { shared, overview, settings, smart, .. } = self;
        Chosen {
            tabs: shared.here.tabs,
            kind: overview.kind,
            name: overview.filter.clone(),
            group: settings.shown.group.clone(),
            words: settings.shown.words.clone(),
            writes: smart.is_writing(),
        }
    }

    /// Goes back to the place before this one, as it was left; without one, to the page that this one belongs to.
    pub fn back(&mut self, ui: &mut Ui<'_>) {
        if let Some(at) = self.previous() {
            self.leave_rule(ui);
            let place = self.trail.before.swap_remove(at);
            self.trail.before.truncate(at);
            self.show_place(ui, place);
        } else if let Some(page) = self.parent() {
            self.leave_rule(ui);
            self.show_library(ui, page);
            self.shared.here.scrolled = Scrolled::default();
            self.trail.here = None;
        }
    }

    /// What the place is called that [`back`](Self::back) leads to.
    pub fn back_name(&self) -> Option<String> {
        let place = self.previous().map(|at| self.trail.before[at].name());
        place.or_else(|| self.parent().map(|page| page.name().to_owned()))
    }

    fn previous(&self) -> Option<usize> {
        let seen = |place: &Place| self.trail.here.as_ref().is_some_and(|here| here.looks_like(place));
        self.trail.before.iter().rposition(|place| self.is_there(place) && !seen(place))
    }

    /// Whether `place` can be shown: a playlist may be deleted or renamed since, a rule saved, and Home leads
    /// to the guide while there is no library.
    fn is_there(&self, place: &Place) -> bool {
        match place.page {
            Page::Tracks => self.shared.playlists.value.is_none() || self.shared.has(&place.source),
            Page::Smart => !place.chosen.writes || self.smart.is_writing(),
            Page::Home => !self.setup.is_needed(),
            _ => true,
        }
    }

    fn parent(&self) -> Option<Page> {
        match self.page {
            Page::Tracks => self.browse.source.parent(),
            Page::Smart if self.smart.is_writing() => Some(Page::Smart),
            Page::Setup if self.setup.is_needed() => None,
            page => page.parent(),
        }
    }

    /// Back also closes the rule that is written; what is not saved can be brought back.
    fn leave_rule(&mut self, ui: &mut Ui<'_>) {
        if self.page == Page::Smart {
            self.smart.put_aside();
            self.smart.offer_what_was_put_aside(ui, &mut self.shared);
        }
    }

    fn show_place(&mut self, ui: &Ui<'_>, place: Place) {
        self.page = place.page;
        self.shared.here.tabs.open_again(place.page, place.chosen.tabs);
        match place.page {
            Page::Tracks => {
                let (source, filter) = (place.source.clone(), place.filter.clone());
                self.search.resume(&source, place.asking.clone());
                self.browse.open_as(ui, &self.shared, source, filter, Some(place.selection.clone()));
            }
            Page::Playlists => {
                (self.overview.kind, self.overview.filter) = (place.chosen.kind, place.chosen.name.clone());
            }
            Page::Settings => {
                let shown = &mut self.settings.shown;
                (shown.group, shown.words) = (place.chosen.group.clone(), place.chosen.words.clone());
                shown.sought = None;
            }
            _ => {}
        }
        self.shared.here.scrolled = Scrolled { offset: place.offset, wanted: Some(place.offset) };
        self.trail.here = Some(Place { source: self.browse.source.clone(), ..place });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn place(page: Page, name: &str) -> Place {
        let source = Source::Artist(name.into());
        Place {
            page,
            source,
            asking: Asking::default(),
            filter: Filter::default(),
            selection: Arc::default(),
            offset: 0.0,
            chosen: Chosen::default(),
        }
    }

    #[test]
    fn only_another_place_is_a_step() {
        let mut trail = Trail::default();
        assert!(!trail.follow(place(Page::Tracks, "A")));
        assert!(!trail.follow(Place {
            offset: 90.0,
            filter: Filter::written("x".into()),
            ..place(Page::Tracks, "A")
        }));
        assert!(trail.follow(place(Page::Tracks, "B")));
        let left = trail.before.last().unwrap();
        assert_eq!((left.offset, left.filter.text.as_str()), (90.0, "x"), "as it was left");
        assert!(trail.follow(place(Page::Stats, "B")));
        assert!(!trail.follow(place(Page::Stats, "C")), "statistics do not show a list of songs");
        for i in 0..2 * MOST {
            trail.follow(place(Page::Tracks, &i.to_string()));
        }
        assert_eq!(trail.before.len(), MOST);
    }
}
