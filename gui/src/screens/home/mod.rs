//! The start page: what to put on now. It orders the sections that musicctl finds, and does what is asked
//! of what is in them.

mod asked;
mod found;
mod playlists;
mod sections;
mod songs;

use cpui::Ui;

use self::asked::Asked;
use self::sections::{Drawer, has_cards};
use crate::components::first_steps::first_steps;
use crate::components::header::header;
use crate::components::loaded::loaded_from_library;
use crate::components::shelf::{ShelfEvent, shelves, waiting_shelf};
use crate::state::daily::Daily;
use crate::state::home::{Home as Known, Items, Page, Section};
use crate::state::player::Player;
use crate::state::shared::Shared;
use crate::state::suggestions::Suggestions;
use crate::theme::space;

/// What this page shows and changes.
pub struct Around<'a> {
    pub home: &'a mut Known,
    pub suggestions: &'a mut Suggestions,
    pub daily: &'a mut Daily,
    pub player: &'a mut Player,
    /// Width of the page.
    pub width: f32,
}

/// Rows of grey cards while the first answer is on its way.
const WAITING: usize = 3;

#[derive(Default)]
pub struct Home {
    /// The section that the arrows went to.
    enter: Option<usize>,
}

impl Home {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, mut around: Around<'_>) {
        around.suggestions.read(ui, shared);
        let page = around.home.page.value.as_ref();
        header(ui, page.map_or("Home", |page| page.greeting.as_str()), "");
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
            Some(page) if page.songs == 0 => first_steps(ui).map(Asked::First),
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
        let ((), area) = shelves(ui, space::PAGE, |ui| {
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
            if page.plays == 0 {
                let hint = "No plays are known yet. “Count what I listen to” in Settings notes them, also in \
                            other players; what you play most then appears here.";
                ui.text(hint).muted().w_fill();
            }
        });
        if self.enter.is_some() {
            ui.request_repaint();
        }
        drawer.shared.scrolled.keep(ui, &area);
        asked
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
