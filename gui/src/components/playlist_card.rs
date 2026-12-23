//! A playlist as its covers, to recognise it by.

use cpui::{Date, Font, FontWeight, IconName, Response, Ui};

use super::card::{Card, Face, Press, more_button, picture_buttons, playing_picture, playing_words};
use super::cover::mosaic;
use super::cover_button::CoverButton;
use super::cut_text::{cut_text, is_cut};
use super::menus::playlist::PlaylistMenu;
use super::menus::{Spot, menu_button, menu_on};
use super::playing_glow::playing_glow;
use super::playing_mark::playing_mark;

use crate::state::asked::PlaylistAction;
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
}

pub enum CardEvent {
    Open,
    Play,
    Menu(PlaylistAction),
}

const HOUR: u64 = 3600;
/// The keys that a card takes: its own, and those that move between cards.
const KEYS: [Key; 7] = [Key::Enter, Key::Left, Key::Right, Key::Up, Key::Down, Key::Home, Key::End];

impl PlaylistCard<'_> {
    /// Returns what the user did, and the area that takes the keyboard.
    pub fn show(&self, ui: &mut Ui<'_>, art: Option<&[Art]>) -> (Option<CardEvent>, Response) {
        // By the last frame, as buttons are drawn before they can be asked.
        let active = ui.local("active", || false);
        let (mut event, mut on_button, mut cut) = (None, false, false);
        let t = ui.theme();
        let card = ui.stack().w(self.width).rounded(t.radius).hover(move |style| style.bg(t.muted));
        // The arrows reach cards that are not drawn yet: CPUI then forgets that it was the keyboard.
        let card = card.focus_within(move |style| style.focus_ring(&t, 1.0));
        let card = if active { card.bg(t.muted) } else { card };
        // The pointer uses the whole card, also where a picture is; the keyboard the area in it.
        let (area, card) = card.children_with_response(|ui| {
            let area = self.area(ui);
            let content = if self.wide { ui.row().gap(space::LARGE) } else { ui.column().gap(space::SMALL) };
            content.w_fill().p(space::SMALL).children(|ui| {
                ui.stack().size(size::COVER_CARD, size::COVER_CARD).children(|ui| {
                    self.covers(ui, art);
                    if active {
                        (event, on_button) = self.buttons(ui);
                    }
                });
                cut = self.words(ui);
            });
            area
        });
        if cut || self.title != self.playlist.name {
            ui.tooltip(&card, &self.playlist.name);
        }
        let menu = menu_on(ui, Spot::with_keys(&card, &area), || self.menu().menu());
        if card.clicked() {
            ui.focus(&area);
        }
        let now = card.hovered() || area.focused() || on_button || menu.open;
        if now != active {
            ui.local_mut("active", || false, |kept| *kept = now);
            ui.request_repaint();
        }
        (menu.event.map(CardEvent::Menu).or(event).or_else(|| Self::opened(ui, &card, &area)), area)
    }

    /// What has the keyboard, and is what a screen reader finds.
    fn area(&self, ui: &mut Ui<'_>) -> Response {
        let radius = ui.theme().radius;
        let playing = match self.playing {
            Some(true) => "Plays now. ",
            Some(false) => "Paused. ",
            None => "",
        };
        let about = format!("{playing}{}. Enter opens it.", amount(self.playlist));
        ui.column().absolute().top(0).bottom(0).left(0).right(0).children(|ui| {
            let area =
                ui.canvas(Sizing::FILL, Sizing::FILL).keys(&KEYS).rounded(radius).pointer_events_none();
            area.aria_role(Role::Button).aria_label(&self.playlist.name).aria_description(about).paint(|_| {})
        })
    }

    fn opened(ui: &Ui<'_>, card: &Response, area: &Response) -> Option<CardEvent> {
        // Only a screen reader clicks the area.
        let open = card.double_clicked() || area.clicked() || ui.key_pressed_on(area, Key::Enter);
        open.then_some(CardEvent::Open)
    }

    /// Returns what the user did, and the area that takes the keyboard.
    pub fn show(&self, ui: &mut Ui<'_>) -> (Option<CardEvent>, Response) {
        let playing = playing_words(self.playing);
        let card = Card {
            name: &self.playlist.name,
            about: format!("{playing}{}. Enter opens it, Space plays it.", amount(self.playlist)),
            width: self.width,
            wide: self.wide,
            tooltip: self.title != self.playlist.name,
            tab_stop: self.tab_stop,
        };
        let used = card.show(ui, self);
        let pressed = match used.press {
            Some(Press::Enter) => Some(CardEvent::Open),
            Some(Press::Space) if self.playlist.tracks > 0 => Some(CardEvent::Play),
            _ => None,
        };
        (used.event.or(pressed), used.area)
    }
}

impl Face for PlaylistCard<'_> {
    type Event = CardEvent;

    fn picture(&self, ui: &mut Ui<'_>) {
        playing_picture(ui, self.playing, |ui| mosaic(ui, self.art, &self.playlist.name, size::COVER_CARD));
    }

    fn buttons(&self, ui: &mut Ui<'_>) -> (Option<CardEvent>, bool) {
        let name = &self.playlist.name;
        let corner = ui.row().absolute().bottom(space::SNUG).right(space::SNUG).gap(space::SNUG);
        corner.children(|ui| {
            let more = format!("More about {name}");
            let more = CoverButton {
                icon: IconName::More,
                name: &more,
                tooltip: "More",
                disabled: false,
                tab_stop: true,
            };
            let more = more.show(ui);
            let menu = menu_button(ui, &more, || self.menu().menu());
            let play = format!("Play {name}");
            let empty = self.playlist.tracks == 0;
            let play = CoverButton {
                icon: IconName::Play,
                name: &play,
                tooltip: if empty { "No songs yet" } else { "Play" },
                disabled: empty,
                tab_stop: false, // the first item of its menu does the same
            };
            let play = play.show(ui);
            let event = play.clicked().then_some(CardEvent::Play);
            let used = menu.open || more.focused();
            (menu.event.map(CardEvent::Menu).or(event), used)
        })
    }

    fn menu(&self, ui: &mut Ui<'_>) -> Option<CardEvent> {
        PlaylistMenu::of(self.playlist, self.locked).items(ui).map(CardEvent::Menu)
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
