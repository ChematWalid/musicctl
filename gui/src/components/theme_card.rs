//! A theme among others: how it looks, its name, and what can be done with it.

use cpui::accesskit::Role;
use cpui::{Font, FontWeight, IconName, Key, Response, Sizing, Ui};

use super::cut_text::cut_text;
use super::menus::{Menu, Spot, menu_button, menu_on};
use super::theme_preview::theme_preview;
use crate::look::{Brightness, Side};
use crate::state::themes::Theme;
use crate::theme::{grown_by_text, size, space};

/// Enter turns it on, and the others go to another card.
const KEYS: [Key; 8] =
    [Key::Enter, Key::Space, Key::Left, Key::Right, Key::Up, Key::Down, Key::Home, Key::End];

pub struct ThemeCard<'a> {
    pub theme: &'a Theme,
    /// Of the desktop: the picture is of this one, if the theme has it.
    pub side: Side,
    /// It is the one that is on.
    pub on: bool,
    /// Something is being changed.
    pub locked: bool,
    /// Tab stops here; the arrows lead to the others.
    pub tab_stop: bool,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum ThemeEvent {
    Use,
    /// Use it, and this side of every theme.
    UseSide(Brightness),
    /// Change it.
    Edit,
    /// Make a new one that begins as it is.
    Copy,
    Rename,
    Export,
    Delete,
}

impl ThemeCard<'_> {
    /// Returns what was asked, and what takes the keyboard. Far out of sight it only has its place and its name, as
    /// there are many.
    pub fn show(&self, ui: &mut Ui<'_>) -> (Option<ThemeEvent>, Response) {
        let height = size::THEME_PREVIEW + grown_by_text(&ui.theme(), size::THEME_WORDS);
        let was_near = ui.local("near", || true);
        let (event, area) = if was_near || self.tab_stop {
            self.whole(ui, height)
        } else {
            (None, ui.stack().w_fill().h(height).children(|ui| self.area(ui, height)))
        };
        let (rect, window) = (area.rect(), ui.window_size().1);
        let is_near = rect.bottom() > -window && rect.y < 2.0 * window;
        if is_near != was_near {
            ui.local_mut("near", || true, |near| *near = is_near);
            ui.request_repaint();
        }
        (event, area)
    }

    fn whole(&self, ui: &mut Ui<'_>, height: f32) -> (Option<ThemeEvent>, Response) {
        let t = ui.theme();
        let card = ui.stack().w_fill().h(height).rounded(t.radius);
        let light = t.muted;
        let card = if self.on { card.bg(light) } else { card.hover(move |style| style.bg(light)) };
        let card = card.focus_within(move |style| style.focus_ring(&t, 1.0));
        let ((area, more), whole) = card.children_with_response(|ui| {
            let area = self.area(ui, height);
            let more = ui.column().w_fill().children(|ui| {
                self.picture(ui);
                self.words(ui)
            });
            (area, more)
        });
        ui.tooltip(&whole, format_args!("{} {}", self.theme.about, self.theme.credit()));
        let button = menu_button(ui, &more, || self.menu());
        let chosen = if button.open {
            button.event
        } else {
            menu_on(ui, Spot::with_keys(&whole, &area), || self.menu()).event
        };
        let pressed = [Key::Enter, Key::Space].into_iter().any(|key| ui.key_pressed_on(&area, key));
        let used = (whole.clicked() || area.clicked() || pressed) && !self.locked && !self.on;
        (chosen.or(used.then_some(ThemeEvent::Use)), area)
    }

    /// What a screen reader finds. Only the one where Tab stops takes keys.
    fn area(&self, ui: &mut Ui<'_>, height: f32) -> Response {
        let radius = ui.theme().radius;
        let state = if self.on { "Is on. " } else { "" };
        let area = ui.canvas(Sizing::FILL, height);
        let area = if self.tab_stop { area.keys(&KEYS) } else { area };
        let area = area.rounded(radius).pointer_events_none().aria_role(Role::Button);
        let area = area.aria_label(format_args!("Theme {}", self.theme.name));
        area.aria_description(format_args!(
            "{state}{} {} {}",
            self.kind(),
            self.theme.about,
            self.theme.credit()
        ))
        .paint(|_| {})
    }

    fn picture(&self, ui: &mut Ui<'_>) {
        let (theme, shelf) = self.theme.drawn(self.side);
        let t = ui.theme();
        let edge = if self.on { t.accent } else { t.border };
        let frame = ui.stack().w_fill().overflow_hidden().rounded(t.radius).border(1, edge);
        frame.children(|ui| theme_preview(ui, theme, shelf));
    }

    /// Returns the button for the menu.
    fn words(&self, ui: &mut Ui<'_>) -> Response {
        let accent = ui.theme().accent;
        let row = ui.row().w_fill().px(space::SMALL).py(space::TIGHT).gap(space::SMALL).items_center();
        row.children(|ui| {
            if self.on {
                ui.icon(IconName::Check).text_color(accent);
            }
            ui.column().w_fill().children(|ui| {
                let name = Font::ui(ui.theme().font_size).weight(FontWeight::MEDIUM);
                cut_text(ui, &self.theme.name, name, |text| text.font_medium());
                ui.text(self.kind()).muted().text_sm().truncate();
            });
            let more = ui.button(format_args!("More about {}", self.theme.name)).icon(IconName::More);
            more.icon_only().ghost().tab_stop(self.tab_stop).tooltip("More").response()
        })
    }

    fn kind(&self) -> &'static str {
        let has = |tag: &str| self.theme.tags.iter().any(|it| it == tag);
        match (has("light"), has("dark")) {
            (true, false) => "Light.",
            (false, true) => "Dark.",
            _ => "Light and dark.",
        }
    }

    fn menu(&self) -> Menu<ThemeEvent> {
        let mut menu = Menu::default();
        let (free, own) = (!self.locked, self.theme.own);
        menu.item("Use", ThemeEvent::Use).when(free && !self.on);
        if self.kind() == "Light and dark." {
            let mut sides = Menu::default();
            sides.item("Always light", ThemeEvent::UseSide(Brightness::Light)).when(free);
            sides.item("Always dark", ThemeEvent::UseSide(Brightness::Dark)).when(free);
            sides.item("As the desktop", ThemeEvent::UseSide(Brightness::Desktop)).when(free);
            menu.more("Use one side", sides);
        }
        if own {
            menu.item("Change", ThemeEvent::Edit).when(free);
        }
        menu.item("Copy and change", ThemeEvent::Copy).when(free);
        if own {
            menu.item("Rename…", ThemeEvent::Rename).when(free);
        }
        menu.item("Export…", ThemeEvent::Export);
        if own {
            menu.line();
            menu.item("Delete", ThemeEvent::Delete).when(free).danger();
        }
        menu
    }
}
