//! The three ways to look at the library.

use cpui::Ui;

use crate::nav::Page;

/// Returns the page to show instead of `page`.
pub fn library_tabs(ui: &mut Ui<'_>, page: Page) -> Option<Page> {
    let mut chosen = page;
    ui.segmented(&mut chosen).aria_label("Library by").children(|g| {
        g.item(Page::Tracks, "Songs");
        g.item(Page::Artists, "Artists");
        g.item(Page::Albums, "Albums");
    });
    (chosen != page).then_some(chosen)
}
