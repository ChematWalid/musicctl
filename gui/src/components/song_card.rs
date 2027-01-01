//! A song or an album as its cover, to play it with one click.

use cpui::{Font, FontWeight, IconName, Response, Ui};

use super::card::{Card, Face, picture_buttons, playing_picture, playing_words};
use super::cover::cover;
use super::cover_button::CoverButton;
use super::cut_text::cut_text;
use super::link_text::{Look, Words, link_text};
use super::menus::Menu;
use crate::state::covers::Art;
use crate::state::library::Source;
use crate::theme::{size, space};

pub struct SongCard<'a, M> {
    pub title: &'a str,
    /// The page that the title leads to.
    pub page: Option<Source>,
    pub artists: &'a [Words],
    /// Below them; may be empty.
    pub note: &'a str,
    /// Before the note.
    pub sign: Sign,
    pub art: &'a Art,
    /// Names the cover, see [`cover`].
    pub of: &'a str,
    /// Whether it plays or is paused; `None` if something else is in the player.
    pub playing: Option<bool>,
    /// What a click on the large button does: its picture, name and explanation.
    pub main: (IconName, &'a str, &'static str),
    /// Whether Enter opens it; else it does what the large button does.
    pub opens: bool,
    pub tab_stop: bool,
    pub menu: &'a dyn Fn() -> Menu<M>,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Sign {
    None,
    Icon(IconName),
    /// Something is being done with it.
    Busy,
}

#[derive(Clone, Debug, PartialEq)]
pub enum SongCardEvent<M> {
    /// What the large button does.
    Play,
    Open,
    /// The page of an artist or album, by its name on the card.
    Page(Source),
    /// The pointer carries it from now on.
    Drag,
    Menu(M),
}

impl<M> SongCard<'_, M> {
    /// Returns what the user did, and the area that takes the keyboard.
    pub fn show(&self, ui: &mut Ui<'_>) -> (Option<SongCardEvent<M>>, Response) {
        let SongCard { title, note, .. } = self;
        let artist: String = self.artists.iter().map(|words| words.text.as_str()).collect();
        let name = if artist.is_empty() { (*title).to_owned() } else { format!("{title}, {artist}") };
        let word = self.main.1;
        let keys = if self.opens { "Enter opens it.".to_owned() } else { format!("Enter: {word}.") };
        let note = if note.is_empty() { String::new() } else { format!("{note}. ") };
        let card = Card {
            name: &name,
            about: format!("{}{note}{keys}", playing_words(self.playing)),
            width: size::CARD,
            wide: false,
            tooltip: false,
            tab_stop: self.tab_stop,
            selected: None,
        };
        let used = card.show(ui, self);
        let pressed = if self.opens { SongCardEvent::Open } else { SongCardEvent::Play };
        let dragged = used.dragged.then_some(SongCardEvent::Drag);
        (used.event.or(dragged).or(used.pressed.then_some(pressed)), used.area)
    }

    fn note(&self, ui: &mut Ui<'_>) {
        ui.row().w_fill().gap(space::TIGHT).items_center().children(|ui| {
            let small = ui.theme().font_size_sm;
            match self.sign {
                Sign::None => {}
                Sign::Icon(icon) => {
                    let muted = ui.theme().muted_foreground;
                    ui.icon(icon).size(small).text_color(muted);
                }
                Sign::Busy => drop(ui.spinner().size(small)),
            }
            quiet(ui, self.note);
        });
    }
}

impl<M> Face for SongCard<'_, M> {
    type Event = SongCardEvent<M>;

    fn picture(&self, ui: &mut Ui<'_>) {
        playing_picture(ui, self.playing, |ui| cover(ui, self.art, self.of, size::COVER_CARD));
    }

    fn buttons(&self, ui: &mut Ui<'_>) -> (Option<Self::Event>, bool) {
        let (icon, main, tooltip) = self.main;
        let main = format!("{main}: {}", self.title);
        let main = CoverButton { icon, name: &main, tooltip, disabled: false, tab_stop: false };
        let (chosen, play, used) = picture_buttons(ui, self.title, &main, self.menu);
        (chosen.map(SongCardEvent::Menu).or(play.then_some(SongCardEvent::Play)), used)
    }

    /// The names tell themselves when they are cut.
    fn words(&self, ui: &mut Ui<'_>) -> (bool, Option<Self::Event>) {
        let t = ui.theme();
        let words = ui.column().w_fill().gap(space::HAIR).items_start();
        words.children(|ui| {
            let look = Look { color: t.foreground, weight: FontWeight::MEDIUM, ..Look::quiet(ui) }.in_row();
            let title = [Words { text: self.title.to_owned(), to: self.page.clone() }];
            let (page, _) = link_text(ui, &title, look);
            let small = Look::small(ui).in_row();
            let (artist, _) = ui.key("artist", |ui| link_text(ui, self.artists, small));
            if !self.note.is_empty() {
                self.note(ui);
            }
            (false, page.or(artist).map(SongCardEvent::Page))
        })
    }

    fn menu(&self) -> Menu<Self::Event> {
        (self.menu)().map(&SongCardEvent::Menu)
    }
}

fn quiet(ui: &mut Ui<'_>, words: &str) {
    let font = Font::ui(ui.theme().font_size_sm);
    cut_text(ui, words, font, |text| text.muted().text_sm().tabular_nums(true));
}
