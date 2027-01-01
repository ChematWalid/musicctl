//! The start page: what to put on now. It orders the sections that Tarab finds, and does what is asked
//! of what is in them.

mod asked;
mod found;
mod playlists;
mod sections;
mod songs;

use cpui::{Date, Ui};

use self::asked::Asked;
use self::sections::{Drawer, has_cards};
use crate::components::first_steps::first_steps;
use crate::components::header::header;
use crate::components::loaded::loaded_from_library;
use crate::components::missing_library::missing_library;
use crate::components::offer_counting::offer_counting;
use crate::components::shelf::{ShelfEvent, shelves, waiting_shelf};
use crate::components::year_card::year_card;
use crate::state::daily::Daily;
use crate::state::home::{Home as Known, Items, Page, Section};
use crate::state::player::Player;
use crate::state::setup::Setup;
use crate::state::shared::Shared;
use crate::state::suggestions::Suggestions;
use crate::state::year::season;
use crate::theme::space;

/// What this page shows and changes.
pub struct Around<'a> {
    pub home: &'a mut Known,
    pub suggestions: &'a mut Suggestions,
    pub daily: &'a mut Daily,
    pub player: &'a mut Player,
    pub setup: &'a mut Setup,
    /// Width of the page.
    pub width: f32,
}

/// Rows of grey cards while the first answer is on its way.
const WAITING: usize = 3;

pub struct Home {
    /// Gives this day.
    pub today: fn() -> Date,
    /// The section that the arrows went to.
    enter: Option<usize>,
}

impl Default for Home {
    fn default() -> Home {
        Home { today: Date::today, enter: None }
    }
}

impl Home {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, mut around: Around<'_>) {
        around.suggestions.read(ui, shared);
        let page = around.home.page.value.as_ref();
        header(ui, shared.here.back.as_deref(), page.map_or("Home", |page| page.greeting.as_str()), "");
        let reading = shared.reading.now(ui);
        loaded_from_library(ui, &around.home.page, reading, |_, _| {});
        let asked = match &around.home.page.value {
            None if around.home.page.error.is_some() => None,
            None => {
                shelves(ui, space::PAGE, |ui| {
                    (0..WAITING).for_each(|i| ui.key(i, |ui| waiting_shelf(ui, around.width)));
                });
                None
            }
            Some(page) if page.songs == 0 && !goes_without_songs(ui, shared, page, around.setup) => {
                begin(ui, around.setup)
            }
            Some(page) => {
                let mut drawer = Drawer {
                    shared: &mut *shared,
                    suggestions: around.suggestions,
                    daily: around.daily,
                    player: around.player,
                    answering: around.home.answering,
                    continues: page.sections.iter().any(|it| matches!(it.items, Items::Resume(_))),
                    behind: around.home.is_behind(),
                    reading: around.home.page.loading || around.home.page.is_new(),
                };
                self.page(ui, page, &mut drawer)
            }
        };
        if let Some(asked) = asked {
            asked.carry_out(ui, shared, &mut around);
        }
    }

    fn page(&mut self, ui: &mut Ui<'_>, page: &Page, drawer: &mut Drawer<'_>) -> Option<Asked> {
        let entered = self.enter.take();
        let mut asked = None;
        let year = season((self.today)()).filter(|_| page.plays > 0);
        let ((), area) = shelves(ui, space::PAGE, |ui| {
            if year.is_some_and(|year| year_card(ui, year)) {
                asked = year.map(Asked::Year);
            }
            for (i, section) in page.sections.iter().enumerate() {
                let enter = entered == Some(i);
                let (event, went) = ui.key(&section.id, |ui| drawer.section(ui, section, enter));
                asked = event.or(asked.take());
                match went {
                    Some(ShelfEvent::Up) => self.enter = beside(&page.sections, i, true),
                    Some(ShelfEvent::Down) => self.enter = beside(&page.sections, i, false),
                    Some(ShelfEvent::More) => asked = Some(Asked::More(section.items.clone())),
                    None => {}
                }
            }
            if page.songs == 0 {
                asked = first_steps(ui).map(Asked::First).or(asked.take());
            } else if page.plays == 0 {
                ui.text("No plays are known yet. What you play most appears here once it is counted.")
                    .muted()
                    .w_fill();
                offer_counting(ui, drawer.shared.without_timers);
            }
        });
        if self.enter.is_some() {
            ui.request_repaint();
        }
        drawer.shared.here.scrolled.keep(ui, &area);
        asked
    }
}

/// Whether there is something to show without any song: recommendations, from what the user likes.
fn goes_without_songs(ui: &Ui<'_>, shared: &Shared, page: &Page, setup: &mut Setup) -> bool {
    setup.read(ui, shared);
    let is_there = setup.now.value.as_ref().is_some_and(|found| found.is_there(setup.without_guide));
    is_there && !page.sections.is_empty()
}

/// What there is to do without any song: find the library, make one, or fill it.
///
/// While it is not known, nothing is shown: it would be gone again in a moment.
fn begin(ui: &mut Ui<'_>, setup: &Setup) -> Option<Asked> {
    let found = setup.now.value.as_ref();
    match found.map(|found| (&found.library.songs.problem, found.needed)) {
        Some((problem, _)) if !problem.is_empty() => missing_library(ui, problem).map(Asked::Missing),
        Some((_, true)) if !setup.without_guide => Some(Asked::SetUp(setup.step)),
        None if setup.now.error.is_none() => None,
        _ => first_steps(ui).map(Asked::First),
    }
}

/// The next section with cards above the one at `i`, or below it.
fn beside(sections: &[Section], i: usize, up: bool) -> Option<usize> {
    if up {
        (0..i).rev().find(|&i| has_cards(&sections[i]))
    } else {
        (i + 1..sections.len()).find(|&i| has_cards(&sections[i]))
    }
}
