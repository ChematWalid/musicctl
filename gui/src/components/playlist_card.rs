//! A playlist as its covers, to recognise it by.

use cpui::{Date, Font, FontWeight, IconName, Ui};

use super::card::{Card, Face, Used, picture_buttons, playing_picture, playing_words};
use super::cover::mosaic;
use super::cover_button::CoverButton;
use super::cut_text::{cut_text, is_cut};
use super::menus::Menu;
use super::menus::playlist::PlaylistMenu;
use super::menus::playlists::PlaylistsMenu;
use crate::state::asked::{PlaylistAction, PlaylistsAction};
use crate::state::covers::Art;
use crate::state::library::Playlist;
use crate::text::{count_tracks, long_day, short_time};
use crate::theme::{DISPLAY, size, space, text};

pub struct PlaylistCard<'a> {
    pub playlist: &'a Playlist,
    /// Its name, or the day it is for.
    pub title: String,
    pub width: f32,
    /// Its words are large and beside the covers, not below them.
    pub wide: bool,
    /// The value that the playlists are sorted by, if there is more to say than the amount.
    pub fact: Option<String>,
    /// Whether it plays or is paused; `None` if something else is in the player.
    pub playing: Option<bool>,
    /// A playlist is being changed.
    pub locked: bool,
    /// Its covers; `None` while they are not known.
    pub art: Option<&'a [Art]>,
    /// Whether Tab stops here.
    pub tab_stop: bool,
    /// Whether it is one of those that are selected; `None` where none can be.
    pub selected: Option<bool>,
    /// The menu is about all that are selected, of which this is one.
    pub together: Option<PlaylistsMenu<'a>>,
}

pub enum CardEvent {
    Open,
    Play,
    Menu(PlaylistAction),
    /// Asked of all that are selected.
    Selected(PlaylistsAction),
}

const HOUR: u64 = 3600;
impl<'a> PlaylistCard<'a> {
    /// `playlist` as it is on its own; one for a day is called by that.
    pub fn of(playlist: &'a Playlist, today: Date) -> PlaylistCard<'a> {
        let title = match &playlist.day {
            Some(_) if playlist.is_of(today) => "Today".to_owned(),
            Some(day) => long_day(day),
            None => playlist.name.clone(),
        };
        PlaylistCard {
            playlist,
            title,
            width: size::CARD,
            wide: false,
            fact: None,
            playing: None,
            locked: false,
            art: None,
            tab_stop: true,
            selected: None,
            together: None,
        }
    }

    pub fn show(&self, ui: &mut Ui<'_>) -> Used<CardEvent> {
        let playing = playing_words(self.playing);
        let card = Card {
            name: &self.playlist.name,
            about: format!("{playing}{}. Enter opens it.", amount(self.playlist)),
            width: self.width,
            wide: self.wide,
            tooltip: self.title != self.playlist.name,
            tab_stop: self.tab_stop,
            selected: self.selected,
        };
        let used = card.show(ui, self);
        Used { event: used.event.or(used.pressed.then_some(CardEvent::Open)), ..used }
    }
}

impl Face for PlaylistCard<'_> {
    type Event = CardEvent;

    fn picture(&self, ui: &mut Ui<'_>) {
        playing_picture(ui, self.playing, |ui| mosaic(ui, self.art, &self.playlist.name, size::COVER_CARD));
    }

    /// Its button for the menu is no stop for Tab, as the first item of the menu does the same.
    fn buttons(&self, ui: &mut Ui<'_>) -> (Option<CardEvent>, bool) {
        let name = &self.playlist.name;
        let play = format!("Play {name}");
        let empty = self.playlist.tracks == 0;
        let play = CoverButton {
            icon: IconName::Play,
            name: &play,
            tooltip: if empty { "No songs yet" } else { "Play" },
            disabled: empty,
            tab_stop: false,
        };
        let (chosen, play, used) = picture_buttons(ui, name, &play, || self.menu());
        (chosen.or(play.then_some(CardEvent::Play)), used)
    }

    fn menu(&self) -> Menu<CardEvent> {
        match &self.together {
            Some(all) => all.menu().map(&CardEvent::Selected),
            None => PlaylistMenu::of(self.playlist, self.locked).menu().map(&CardEvent::Menu),
        }
    }

    fn words(&self, ui: &mut Ui<'_>) -> (bool, Option<CardEvent>) {
        let t = ui.theme();
        ui.column().w_fill().gap(space::HAIR).items_start().children(|ui| {
            let cut = is_cut(ui, &self.title, Font::ui(t.font_size).weight(FontWeight::MEDIUM));
            let title = ui.text(&self.title).line_clamp(2).w_fill();
            if self.wide {
                let large = title.font(DISPLAY).font_bold().text_size(text::DISPLAY_SMALL);
                large.line_height(text::DISPLAY_SMALL * 1.15);
                quiet(ui, &self.playlist.name);
            } else {
                title.font_medium();
            }
            quiet(ui, &amount(self.playlist));
            if let Some(fact) = &self.fact {
                quiet(ui, fact);
            }
            (cut, None)
        })
    }
}

fn quiet(ui: &mut Ui<'_>, words: &str) {
    let font = Font::ui(ui.theme().font_size_sm);
    cut_text(ui, words, font, |text| text.muted().text_sm().tabular_nums(true));
}

/// "20 songs · 1 h 5 min"
fn amount(playlist: &Playlist) -> String {
    match (playlist.tracks, playing_time(playlist)) {
        (0, _) => "No songs yet".to_owned(),
        (count, None) => count_tracks(count),
        (count, Some(time)) => format!("{} · {time}", count_tracks(count)),
    }
}

/// "1 h 5 min", or "about 1 h" when some lengths are not known; `None` if none is.
pub fn playing_time(playlist: &Playlist) -> Option<String> {
    match (playlist.duration, playlist.untimed) {
        (0, _) => None,
        (seconds, 0) => Some(short_time(seconds)),
        (seconds @ 0..HOUR, _) => Some(format!("about {}", short_time(seconds))),
        (seconds, _) => Some(format!("about {}", short_time((seconds + HOUR / 2) / HOUR * HOUR))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_amount_says_what_is_known() {
        let amount = |tracks, duration, untimed| {
            super::amount(&Playlist { tracks, duration, untimed, ..Playlist::default() })
        };
        assert_eq!(amount(20, 3_900, 0), "20 songs · 1 h 5 min");
        assert_eq!(amount(2, 3_900, 1), "2 songs · about 1 h");
        assert_eq!(amount(2, 600, 1), "2 songs · about 10 min");
        assert_eq!(amount(1, 0, 1), "1 song");
        assert_eq!(amount(0, 0, 0), "No songs yet");
    }
}
