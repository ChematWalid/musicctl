//! All themes as cards: those of the user, those of Tarab, and those with the colours of other projects.

use cpui::{Key, Response, Ui};

use super::theme_card::{ThemeCard, ThemeEvent};
use crate::look::Side;
use crate::state::themes::{Filter, Theme};
use crate::theme::{grown, size, space};

pub struct ThemeGrid<'a, 'p> {
    pub themes: &'a [Theme],
    pub filter: &'p Filter,
    /// The name of the one that is on.
    pub on: &'p str,
    pub side: Side,
    pub locked: bool,
    /// The name of the one that gets the keyboard now.
    pub focus: Option<&'p str>,
}

/// What happened while the cards were drawn.
#[derive(Default)]
struct Done<'a> {
    event: Option<(&'a Theme, ThemeEvent)>,
    /// The arrows, or a click, went to the card at this place.
    next: Option<usize>,
}

impl<'a> ThemeGrid<'a, '_> {
    /// Returns what was asked of which theme.
    pub fn show(&self, ui: &mut Ui<'_>) -> Option<(&'a Theme, ThemeEvent)> {
        let groups = self.groups();
        let all: Vec<&Theme> = groups.iter().flat_map(|(_, themes)| themes.iter().copied()).collect();
        if all.is_empty() {
            ui.empty("No theme like that").description("Choose another kind, or other words.");
            return None;
        }
        let on = all.iter().position(|theme| theme.name == self.on).unwrap_or(0);
        let (at, wanted) = ui.local("at", || (None::<usize>, false));
        let asked = self.focus.map(|name| all.iter().position(|theme| theme.name == name).unwrap_or(on));
        let (at, wanted) = (asked.or(at), wanted || asked.is_some());
        let at = at.filter(|at| *at < all.len()).unwrap_or(on);
        let (mut done, mut from) = (Done::default(), 0);
        for (title, themes) in &groups {
            let usual = ui.theme().font_size;
            ui.heading(title).text_size(usual).font_medium();
            ui.key(title, |ui| self.group(ui, themes, (from, at, wanted), &mut done));
            from += themes.len();
        }
        let next = done.next.map(|next| next.min(all.len() - 1));
        ui.local_mut("at", || (None, false), |kept| *kept = (next.or(asked).or(kept.0), next.is_some()));
        if next.is_some() {
            ui.request_repaint();
        }
        done.event
    }

    /// Titles and what is below each; none is empty.
    fn groups(&self) -> Vec<(&'static str, Vec<&'a Theme>)> {
        let of = |wanted: usize| {
            let kind = |theme: &Theme| if theme.own { 0 } else { 1 + usize::from(!theme.source.is_empty()) };
            let fitting = self.themes.iter().filter(|it| it.problem.is_empty() && self.filter.fits(it));
            let mut found: Vec<_> = fitting.filter(|theme| kind(theme) == wanted).collect();
            if wanted != 1 {
                found.sort_by_key(|it| (it.family_name().to_lowercase(), it.name.to_lowercase()));
            }
            found
        };
        let titles = ["Yours", "Made for Tarab", "Palettes that many people know"];
        titles.into_iter().zip((0..3).map(of)).filter(|(_, themes)| !themes.is_empty()).collect()
    }

    /// `from` is the place of the first card, and `at` that of the one where Tab stops, which gets the keyboard if that
    /// is `wanted`.
    fn group(
        &self,
        ui: &mut Ui<'_>,
        themes: &[&'a Theme],
        (from, at, wanted): (usize, usize, bool),
        done: &mut Done<'a>,
    ) {
        let least = grown(&ui.theme(), size::THEME_CARD);
        let columns = ui.local("columns", || 1.0_f32);
        let grid = ui.grid(least).w_fill().gap(space::MEDIUM);
        let ((), area) = grid.children_with_response(|ui| {
            for (place, theme) in themes.iter().enumerate() {
                let i = from + place;
                let card = ThemeCard {
                    theme,
                    side: self.side,
                    on: theme.name == self.on,
                    locked: self.locked,
                    tab_stop: i == at,
                };
                let (event, area) = ui.key(&theme.name, |ui| card.show(ui));
                if i == at && wanted {
                    ui.focus(&area);
                    ui.scroll_into_view(&area);
                }
                done.next = step(ui, &area, i, columns).or(event.map(|_| i)).or(done.next);
                done.event = event.map(|event| (*theme, event)).or(done.event.take());
            }
        });
        let columns = ((area.rect().w + space::MEDIUM) / (least + space::MEDIUM)).floor().max(1.0);
        ui.local_mut("columns", || 1.0_f32, |kept| *kept = columns);
    }
}

/// Where the arrow that was pressed on the card at `i` leads, with so many `columns`.
fn step(ui: &Ui<'_>, area: &Response, i: usize, columns: f32) -> Option<usize> {
    let row = (columns as usize).max(1);
    let ways = [
        (Key::Left, i.saturating_sub(1)),
        (Key::Right, i + 1),
        (Key::Up, i.saturating_sub(row)),
        (Key::Down, i + row),
        (Key::Home, 0),
        (Key::End, usize::MAX),
    ];
    ways.into_iter().find(|(key, _)| ui.key_pressed_on(area, *key)).map(|(_, to)| to)
}
