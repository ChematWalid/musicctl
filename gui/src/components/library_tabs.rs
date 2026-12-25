//! The three ways to look at the library, at the top of each, so that the switch does not move.

use cpui::Ui;

use super::back_button::back_button;
use crate::nav::Page;
use crate::theme::{size, space};

/// `back` is the name of the place that Back leads to, and `more` is drawn after the switch. Returns the page to
/// show instead of `page`.
pub fn library_tabs(
    ui: &mut Ui<'_>,
    page: Page,
    back: Option<&str>,
    more: impl FnOnce(&mut Ui<'_>),
) -> Option<Page> {
    let mut chosen = page;
    let row = ui.flow().w_fill().min_h(size::HIT).gap(space::MEDIUM).items_center();
    row.children(|ui| {
        back_button(ui, back);
        switch(ui, &mut chosen);
        more(ui);
    });
    (chosen != page).then_some(chosen)
}

fn switch(ui: &mut Ui<'_>, chosen: &mut Page) {
    ui.segmented(chosen).aria_label("Library by").children(|g| {
        g.item(Page::Tracks, "Songs");
        g.item(Page::Artists, "Artists");
        g.item(Page::Albums, "Albums");
    });
}
