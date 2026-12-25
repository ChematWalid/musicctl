//! Where the user was, to go back there: one history for all pages.

use std::sync::Arc;

use cpui::{Response, Ui};

use super::browse::Selected;
use super::filter::Filter;
use super::library::Source;
use super::model::Model;
use super::search::Asking;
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
        self.page == other.page && (self.page != Page::Tracks || self.source == other.source)
    }
}

#[derive(Debug, Default)]
pub struct Trail {
    /// The latest last.
    before: Vec<Place>,
    here: Option<Place>,
}

impl Trail {
    /// The place that Back leads to.
    pub fn last(&self) -> Option<&Place> {
        self.before.last()
    }

    /// Notes that the user is `here`. For every frame. Returns whether that is another place than before.
    fn follow(&mut self, here: Place) -> bool {
        let left =
            self.here.replace(here).filter(|left| Some(true) != self.here.as_ref().map(|h| h.is_at(left)));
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
            offset: self.shared.scrolled.offset,
        };
        if self.trail.follow(here) {
            self.shared.scrolled = Scrolled::default();
        }
    }

    /// Goes back to the place before this one, as it was left.
    ///
    /// A place that was deleted or renamed since is left out.
    pub fn back(&mut self, ui: &Ui<'_>) {
        let playlists = self.shared.playlists.value.as_deref();
        let is_there = |place: &Place| match place.source.playlist() {
            Some(name) if place.page == Page::Tracks => {
                playlists.is_none_or(|playlists| playlists.iter().any(|playlist| playlist.name == name))
            }
            _ => true,
        };
        while let Some(place) = self.trail.before.pop() {
            if !is_there(&place) {
                continue;
            }
            self.page = place.page;
            if place.page == Page::Tracks {
                let (source, filter) = (place.source.clone(), place.filter.clone());
                self.search.resume(&source, place.asking.clone());
                self.browse.open_as(ui, &self.shared, source, filter, Some(place.selection.clone()));
            }
            self.shared.scrolled = Scrolled { offset: place.offset, wanted: Some(place.offset) };
            self.trail.here = Some(Place { source: self.browse.source.clone(), ..place });
            return;
        }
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
        let left = trail.last().unwrap();
        assert_eq!((left.offset, left.filter.text.as_str()), (90.0, "x"), "as it was left");
        assert!(trail.follow(place(Page::Stats, "B")));
        assert!(!trail.follow(place(Page::Stats, "C")), "statistics do not show a list of songs");
        for i in 0..2 * MOST {
            trail.follow(place(Page::Tracks, &i.to_string()));
        }
        assert_eq!(trail.before.len(), MOST);
    }
}
