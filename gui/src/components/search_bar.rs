//! The fields for words to search and for a filter.

use cpui::{IconName, Key, Ui};

use crate::theme::space;

pub struct SearchBar<'a> {
    pub search: &'a mut String,
    pub filter: &'a mut String,
    /// Puts the cursor into the search field.
    pub focus: bool,
    /// Whether what is shown was searched, and filtered: emptying the field then ends that.
    pub searched: bool,
    pub filtered: bool,
}

pub enum SearchEvent {
    Search,
    Filter,
    /// Escape in the filter field: no filter, and back to the songs.
    LeaveFilter,
}

pub fn search_bar(ui: &mut Ui<'_>, bar: SearchBar<'_>) -> Option<SearchEvent> {
    ui.row().w_fill().gap(space::SMALL).children(|ui| {
        let search = ui
            .text_input(bar.search)
            .placeholder("Search tags and lyrics")
            .aria_label("Search")
            .icon(IconName::Search)
            .clearable()
            .w_fill()
            .response();
        if bar.focus {
            ui.focus(&search);
        }
        let filter = ui
            .text_input(bar.filter)
            .placeholder("Filter, e.g. genre:rap plays>3")
            .aria_label("Filter")
            .clearable()
            .w_fill()
            .tooltip("Press Enter to apply. `musicctl query` lists all fields.")
            .response();
        // The field gives up the keyboard on Escape before it can be asked.
        let had_keyboard = ui.local_mut("filter", || false, |had| std::mem::replace(had, filter.focused()));
        if had_keyboard && ui.key_pressed(Key::Escape) {
            Some(SearchEvent::LeaveFilter)
        } else if search.submitted() || (search.changed() && bar.search.is_empty() && bar.searched) {
            Some(SearchEvent::Search)
        } else if filter.submitted() || (filter.changed() && bar.filter.is_empty() && bar.filtered) {
            Some(SearchEvent::Filter)
        } else {
            None
        }
    })
}
