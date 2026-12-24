//! The field for words to search, and where to look for them.

use cpui::{IconName, Key, Ui};

use super::own_keys::keep_keys;
use crate::text::shortened;
use crate::theme::space;

pub struct SearchBar<'a> {
    pub typed: &'a mut String,
    /// The playlist that is open, and whether to look everywhere instead.
    pub place: Option<(&'a str, &'a mut bool)>,
    /// Puts the cursor into the field.
    pub focus: bool,
}

pub enum SearchEvent {
    /// Other words, or another place.
    Typed,
    /// Enter: play the best result.
    Play,
    /// Down: into the results.
    Enter,
    /// Escape in an empty field: back to the songs.
    Leave,
}

/// The field gives up the keyboard on Escape before it can be asked, so `focused` is that of the last frame.
/// The key Down only moves the cursor in longer texts, so it can be used here.
pub fn search_bar(ui: &mut Ui<'_>, bar: SearchBar<'_>) -> Option<SearchEvent> {
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        let field = ui
            .text_input(bar.typed)
            .placeholder("Search songs, artists, albums, playlists and lyrics")
            .aria_label("Search")
            .icon(IconName::Search)
            .clearable()
            .w_fill()
            .response();
        if bar.focus {
            ui.focus(&field);
        }
        keep_keys(&field);
        let mut event = field.changed().then_some(SearchEvent::Typed);
        if let Some((playlist, everywhere)) = bar.place.filter(|_| !bar.typed.is_empty()) {
            let place = ui.segmented(everywhere).aria_label("Where to search");
            let moved = place.children(|places| {
                places.item(false, format_args!("In {}", shortened(playlist, 20)));
                places.item(true, "Everywhere");
            });
            event = moved.then_some(SearchEvent::Typed).or(event);
        }
        let had_keyboard = ui.local_mut("focused", || false, |had| std::mem::replace(had, field.focused()));
        if had_keyboard && ui.key_pressed(Key::Escape) {
            if bar.typed.is_empty() {
                return Some(SearchEvent::Leave);
            }
            bar.typed.clear();
            ui.focus(&field);
            return Some(SearchEvent::Typed);
        }
        if field.submitted() {
            return Some(SearchEvent::Play);
        }
        let down = ui.key_pressed_on(&field, Key::Down);
        down.then_some(SearchEvent::Enter).or(event)
    })
}
