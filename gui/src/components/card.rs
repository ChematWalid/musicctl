//! What stands for music among others: a picture with buttons on it, and words. One of a kind for songs,
//! albums and playlists.

use cpui::accesskit::Role;
use cpui::{IconName, Key, Response, Sizing, Ui};

use super::cover_button::CoverButton;
use super::draggable::drag_started;
use super::menus::{Menu, Spot, menu_button, menu_on};
use super::playing_glow::playing_glow;
use super::playing_mark::playing_mark;
use crate::theme::{cover_radius, size, space};

/// The keys that a card takes: its own, and those that move between cards.
const KEYS: [Key; 7] = [Key::Enter, Key::Left, Key::Right, Key::Up, Key::Down, Key::Home, Key::End];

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
    /// Whether it is one of those that are selected; `None` where none can be.
    pub selected: Option<bool>,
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
    fn menu(&self) -> Menu<Self::Event>;
}

/// What happened to a card.
pub struct Used<E> {
    pub event: Option<E>,
    /// With Enter, a double click or a screen reader.
    pub pressed: bool,
    /// Clicked once.
    pub clicked: bool,
    /// Its check mark was used.
    pub marked: bool,
    /// Its menu was asked for with the pointer.
    pub asked: bool,
    /// The pointer carries it from now on.
    pub dragged: bool,
    /// What takes the keyboard.
    pub area: Response,
}

impl Card<'_> {
    /// Whether it is active is known from the last frame, as buttons are drawn before they can be asked. One
    /// that Tab passes over takes the keyboard in the frame after the click. The arrows reach cards that are
    /// not drawn yet: CPUI then forgets that it was the keyboard. The pointer uses the whole card, also where
    /// a picture is; the keyboard the area in it, which only a screen reader clicks.
    pub fn show<F: Face>(&self, ui: &mut Ui<'_>, face: &F) -> Used<F::Event> {
        let active = ui.local("active", || false);
        let taken = ui.local("taken", || false);
        let (mut event, mut on_button, mut marked, mut cut, mut link) = (None, false, false, false, None);
        let t = ui.theme();
        let card = ui.stack().w(self.width).rounded(t.radius).hover(move |style| style.bg(t.muted));
        let card = card.focus_within(move |style| style.focus_ring(&t, 1.0));
        let card = if active || self.selected == Some(true) { card.bg(t.muted) } else { card };
        let (area, card) = card.children_with_response(|ui| {
            let area = self.area(ui, self.tab_stop || taken);
            let content = if self.wide { ui.row().gap(space::LARGE) } else { ui.column().gap(space::SMALL) };
            content.w_fill().p(space::SMALL).children(|ui| {
                ui.stack().size(size::COVER_CARD, size::COVER_CARD).children(|ui| {
                    face.picture(ui);
                    if active {
                        (event, on_button) = face.buttons(ui);
                    }
                    marked = self.check_mark(ui, active);
                });
                (cut, link) = face.words(ui);
            });
            area
        });
        if cut || self.tooltip {
            ui.tooltip(&card, self.name);
        }
        let menu = menu_on(ui, Spot::with_keys(&card, &area), || face.menu());
        let clicked = card.clicked();
        if clicked || marked || taken {
            ui.focus(&area);
        }
        note(ui, "taken", taken, clicked || marked);
        note(ui, "active", active, card.hovered() || area.focused() || on_button || menu.open);
        let pressed = card.double_clicked() || area.clicked() || ui.key_pressed_on(&area, Key::Enter);
        let dragged = drag_started(ui, card.hovered().then_some(0)).is_some() && !menu.open;
        let asked = card.secondary_clicked();
        Used { event: menu.event.or(event).or(link), pressed, clicked, marked, asked, dragged, area }
    }

    /// In the corner that has nothing else, on a card that is `active` or selected. Returns whether it was used. The
    /// keyboard has a key for it. Around the mark too, where a click on the card would select nothing else.
    fn check_mark(&self, ui: &mut Ui<'_>, active: bool) -> bool {
        let Some(mut now) = self.selected.filter(|chosen| active || *chosen) else { return false };
        let t = ui.theme();
        let side = t.font_size + 2.0 + 2.0 * space::SNUG;
        let corner = ui.row().absolute().top(space::SNUG).right(space::SNUG).size(side, side).p(space::SNUG);
        let (changed, corner) =
            corner.overflow_hidden().rounded(t.radius).bg_surface().children_with_response(|ui| {
                let mark = ui.checkbox(&mut now, "").aria_label(format_args!("Select {}", self.name));
                mark.tab_stop(false).tooltip("Select").changed()
            });
        changed || corner.clicked()
    }

    /// What has the keyboard if it is `reachable`, and is what a screen reader finds.
    ///
    /// What takes no keys is no stop for Tab either.
    fn area(&self, ui: &mut Ui<'_>, reachable: bool) -> Response {
        let t = ui.theme();
        let (radius, chosen) = (t.radius, self.selected == Some(true));
        let whole = ui.column().absolute().top(0).bottom(0).left(0).right(0).rounded(radius);
        let whole = if chosen { whole.border(2, t.accent) } else { whole };
        whole.children(|ui| {
            let area = ui.canvas(Sizing::FILL, Sizing::FILL);
            let area = if reachable { area.keys(&KEYS) } else { area };
            let area = area.rounded(radius).pointer_events_none().aria_role(Role::Button);
            let chosen = if chosen { "Selected. " } else { "" };
            area.aria_label(self.name).aria_description(format_args!("{chosen}{}", self.about)).paint(|_| {})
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

/// The two buttons on the picture of `name`: one opens `menu`, `main` is what a click does. Tab passes over both,
/// as the card has keys for the same. Returns what was chosen in the menu, whether `main` was clicked, and
/// whether the keyboard or the menu is here.
pub fn picture_buttons<E>(
    ui: &mut Ui<'_>,
    name: &str,
    main: &CoverButton<'_>,
    menu: impl FnOnce() -> Menu<E>,
) -> (Option<E>, bool, bool) {
    let corner = ui.row().absolute().bottom(space::SNUG).right(space::SNUG).gap(space::SNUG);
    corner.children(|ui| {
        let more = format!("More about {name}");
        let more = CoverButton {
            icon: IconName::More,
            name: &more,
            tooltip: "More",
            disabled: false,
            tab_stop: false,
        }
        .show(ui);
        let menu = menu_button(ui, &more, menu);
        let clicked = ui.key("main", |ui| main.show(ui)).clicked();
        (menu.event, clicked, menu.open || more.focused())
    })
}
