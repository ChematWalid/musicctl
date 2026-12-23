//! What stands for music among others: a picture with buttons on it, and words. One of a kind for songs,
//! albums and playlists.

use cpui::accesskit::Role;
use cpui::{IconName, Key, Response, Sizing, Ui};

use super::cover_button::CoverButton;
use super::playing_glow::playing_glow;
use super::playing_mark::playing_mark;
use crate::theme::{cover_radius, size, space};

/// The keys that a card takes: its own, and those that move between cards.
const KEYS: [Key; 8] =
    [Key::Enter, Key::Space, Key::Left, Key::Right, Key::Up, Key::Down, Key::Home, Key::End];

pub struct Card<'a> {
    pub name: &'a str,
    /// The rest that a screen reader says.
    pub about: String,
    pub width: f32,
    /// Its words are beside the picture, not below it.
    pub wide: bool,
    /// The pointer is told its name, even if none of its words is cut.
    pub tooltip: bool,
    /// Whether Tab stops here.
    pub tab_stop: bool,
}

/// What is on a card.
pub trait Face {
    type Event;
    fn picture(&self, ui: &mut Ui<'_>);
    /// On the picture, under the pointer and with the keyboard. Returns what was chosen, and whether the
    /// keyboard or a menu is on one.
    fn buttons(&self, ui: &mut Ui<'_>) -> (Option<Self::Event>, bool);
    /// Returns whether some may be cut, and what was chosen in them.
    fn words(&self, ui: &mut Ui<'_>) -> (bool, Option<Self::Event>);
    /// The items of its menu.
    fn menu(&self, ui: &mut Ui<'_>) -> Option<Self::Event>;
}

/// How a card itself was used.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Press {
    /// With Enter, a double click or a screen reader.
    Enter,
    Space,
}

/// What happened to a card.
pub struct Used<E> {
    pub event: Option<E>,
    pub press: Option<Press>,
    /// What takes the keyboard.
    pub area: Response,
}

impl Card<'_> {
    pub fn show<F: Face>(&self, ui: &mut Ui<'_>, face: &F) -> Used<F::Event> {
        // By the last frame, as buttons are drawn before they can be asked.
        let active = ui.local("active", || false);
        // One that Tab passes over takes the keyboard in the frame after the click.
        let taken = ui.local("taken", || false);
        let (mut event, mut on_button, mut cut, mut link) = (None, false, false, None);
        let t = ui.theme();
        let card = ui.stack().w(self.width).rounded(t.radius).hover(move |style| style.bg(t.muted));
        // The arrows reach cards that are not drawn yet: CPUI then forgets that it was the keyboard.
        let card = card.focus_within(move |style| style.focus_ring(&t, 1.0));
        let card = if active { card.bg(t.muted) } else { card };
        // The pointer uses the whole card, also where a picture is; the keyboard the area in it.
        let (area, card) = card.children_with_response(|ui| {
            let area = self.area(ui, self.tab_stop || taken);
            let content = if self.wide { ui.row().gap(space::LARGE) } else { ui.column().gap(space::SMALL) };
            content.w_fill().p(space::SMALL).children(|ui| {
                ui.stack().size(size::COVER_CARD, size::COVER_CARD).children(|ui| {
                    face.picture(ui);
                    if active {
                        (event, on_button) = face.buttons(ui);
                    }
                });
                (cut, link) = face.words(ui);
            });
            area
        });
        if cut || self.tooltip {
            ui.tooltip(&card, self.name);
        }
        let chosen = ui.context_menu(&card).children(|ui| face.menu(ui)).flatten();
        let clicked = card.clicked();
        if clicked || taken {
            ui.focus(&area);
        }
        note(ui, "taken", taken, clicked);
        note(ui, "active", active, card.hovered() || area.focused() || on_button);
        Used { event: chosen.or(event).or(link), press: pressed(ui, &card, &area), area }
    }

    /// What has the keyboard if it is `reachable`, and is what a screen reader finds.
    fn area(&self, ui: &mut Ui<'_>, reachable: bool) -> Response {
        let radius = ui.theme().radius;
        ui.column().absolute().top(0).bottom(0).left(0).right(0).children(|ui| {
            let area = ui.canvas(Sizing::FILL, Sizing::FILL);
            // What takes no keys is no stop for Tab either.
            let area = if reachable { area.keys(&KEYS) } else { area };
            let area = area.rounded(radius).pointer_events_none().aria_role(Role::Button);
            area.aria_label(self.name).aria_description(&self.about).paint(|_| {})
        })
    }
}

/// Keeps `now` for the next frame, which comes at once if it is not as `before`.
fn note(ui: &mut Ui<'_>, name: &'static str, before: bool, now: bool) {
    if now != before {
        ui.local_mut(name, || false, |kept| *kept = now);
        ui.request_repaint();
    }
}

fn pressed(ui: &Ui<'_>, card: &Response, area: &Response) -> Option<Press> {
    // Only a screen reader clicks the area.
    if card.double_clicked() || area.clicked() || ui.key_pressed_on(area, Key::Enter) {
        Some(Press::Enter)
    } else {
        ui.key_pressed_on(area, Key::Space).then_some(Press::Space)
    }
}

/// Draws `picture`; what plays has a glow around it and a sign in a corner.
pub fn playing_picture(ui: &mut Ui<'_>, playing: Option<bool>, picture: impl FnOnce(&mut Ui<'_>)) {
    playing_glow(ui, size::COVER_CARD, playing, picture);
    if let Some(playing) = playing {
        let corner = ui.column().absolute().top(space::SNUG).left(space::SNUG).overflow_hidden();
        corner
            .rounded(cover_radius(size::COVER_ROW))
            .children(|ui| playing_mark(ui, size::COVER_ROW, playing));
    }
}

/// What a screen reader says before the rest.
pub fn playing_words(playing: Option<bool>) -> &'static str {
    match playing {
        Some(true) => "Plays now. ",
        Some(false) => "Paused. ",
        None => "",
    }
}

/// The two buttons on a picture: `more` opens `menu`, `main` is what a click does. Returns what was chosen in
/// the menu, whether `main` was clicked, and whether the keyboard or the menu is here.
pub fn picture_buttons<E>(
    ui: &mut Ui<'_>,
    more: &CoverButton<'_>,
    main: &CoverButton<'_>,
    menu: impl FnOnce(&mut Ui<'_>) -> Option<E>,
) -> (Option<E>, bool, bool) {
    let corner = ui.row().absolute().bottom(space::SNUG).right(space::SNUG).gap(space::SNUG);
    corner.children(|ui| {
        let more = more.show(ui);
        let mut open = false;
        let chosen = ui.dropdown_menu(&more).children(|ui| {
            open = true;
            menu(ui)
        });
        let clicked = ui.key("main", |ui| main.show(ui)).clicked();
        (chosen.flatten(), clicked, open || more.focused())
    })
}

/// The button for the menu of `name`, which is what a screen reader calls it.
pub fn more_button(name: &str) -> CoverButton<'_> {
    CoverButton { icon: IconName::More, name, tooltip: "More", disabled: false, tab_stop: true }
}
