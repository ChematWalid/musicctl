//! A song or an album as its cover, to play it with one click.

use cpui::{Font, FontWeight, IconName, Response, Ui};

use super::card::{Card, Face, Press, picture_buttons, playing_picture, playing_words};
use super::cover::cover;
use super::cover_button::CoverButton;
use super::cut_text::{cut_text, is_cut};
use crate::state::covers::Art;
use crate::theme::{size, space};

pub struct SongCard<'a, M> {
    pub title: &'a str,
    pub artist: &'a str,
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
    /// The same for the button that opens the menu.
    pub more: (IconName, &'a str, &'static str),
    /// Whether Enter opens it; else it plays it, as Space does.
    pub opens: bool,
    pub tab_stop: bool,
    /// The items of its menu.
    pub menu: &'a dyn Fn(&mut Ui<'_>) -> Option<M>,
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
    Menu(M),
}

impl<M> SongCard<'_, M> {
    /// Returns what the user did, and the area that takes the keyboard.
    pub fn show(&self, ui: &mut Ui<'_>) -> (Option<SongCardEvent<M>>, Response) {
        let SongCard { title, artist, note, .. } = self;
        let name = if artist.is_empty() { (*title).to_owned() } else { format!("{title}, {artist}") };
        let word = self.main.1;
        let keys =
            if self.opens { "Enter opens it, Space plays it.".to_owned() } else { format!("Enter: {word}.") };
        let note = if note.is_empty() { String::new() } else { format!("{note}. ") };
        let card = Card {
            name: &name,
            about: format!("{}{note}{keys}", playing_words(self.playing)),
            width: size::CARD,
            wide: false,
            tooltip: false,
            tab_stop: self.tab_stop,
        };
        let used = card.show(ui, self);
        let pressed = used.press.map(|press| match press {
            Press::Enter if self.opens => SongCardEvent::Open,
            _ => SongCardEvent::Play,
        });
        (used.event.or(pressed), used.area)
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
        let ((icon, more, tooltip), title) = (self.more, self.title);
        let more = format!("{more}: {title}");
        let more = CoverButton { icon, name: &more, tooltip, disabled: false, tab_stop: true };
        let (icon, main, tooltip) = self.main;
        let main = format!("{main}: {title}");
        let main = CoverButton { icon, name: &main, tooltip, disabled: false, tab_stop: false };
        let (chosen, play, used) = picture_buttons(ui, &more, &main, self.menu);
        (chosen.map(SongCardEvent::Menu).or(play.then_some(SongCardEvent::Play)), used)
    }

    fn words(&self, ui: &mut Ui<'_>) -> bool {
        let t = ui.theme();
        let words = ui.column().w_fill().h(size::CARD_WORDS).gap(space::HAIR).items_start();
        words.children(|ui| {
            let font = Font::ui(t.font_size).weight(FontWeight::MEDIUM);
            let cut = is_cut(ui, self.title, font) | is_cut(ui, self.artist, Font::ui(t.font_size_sm));
            cut_text(ui, self.title, font, |text| text.font_medium());
            quiet(ui, self.artist);
            if !self.note.is_empty() {
                self.note(ui);
            }
            cut
        })
    }

    fn menu(&self, ui: &mut Ui<'_>) -> Option<Self::Event> {
        (self.menu)(ui).map(SongCardEvent::Menu)
    }
}

fn quiet(ui: &mut Ui<'_>, words: &str) {
    let font = Font::ui(ui.theme().font_size_sm);
    cut_text(ui, words, font, |text| text.muted().text_sm().tabular_nums(true));
}
