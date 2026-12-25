//! A theme among others: how it looks, its name, and what can be done with it.

use cpui::accesskit::Role;
use cpui::{IconName, Ui};

use super::menus::Menu;
use super::more_button::{more_button, row_menu};
use super::pressable::Pressable;
use super::theme_preview::theme_preview;
use crate::look::{Look, Side};
use crate::state::themes::Theme;
use crate::theme::{self, Tint, grown, size, space};

pub struct ThemeCard<'a> {
    pub theme: &'a Theme,
    /// Of the desktop: the picture is of this one, if the theme has it.
    pub side: Side,
    /// It is the one that is on.
    pub on: bool,
    /// Something is being changed.
    pub locked: bool,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum ThemeEvent {
    Use,
    /// Change it.
    Edit,
    /// Make a new one that begins as it is.
    Copy,
    Rename,
    Export,
    Delete,
}

impl ThemeCard<'_> {
    pub fn show(&self, ui: &mut Ui<'_>) -> Option<ThemeEvent> {
        let Theme { name, about, .. } = self.theme;
        let height = size::THEME_PREVIEW + grown(&ui.theme(), size::THEME_WORDS);
        let state = if self.on { "Is on. " } else { "" };
        let card = Pressable {
            role: Role::Button,
            name: &format!("Theme {name}"),
            about: &format!("{state}{about}"),
            height,
            chosen: self.on,
        };
        let mut more = None;
        let used = card.show(ui, |ui| {
            ui.column().w_fill().children(|ui| {
                self.picture(ui);
                more = Some(self.words(ui));
            });
        });
        let more = more?;
        ui.tooltip(&used.whole, about);
        let menu = row_menu(ui, &used.whole, &more, || self.menu());
        let usable = !self.locked && !self.on;
        menu.event.or((used.used && usable).then_some(ThemeEvent::Use))
    }

    fn picture(&self, ui: &mut Ui<'_>) {
        let look = Look { values: self.theme.values.clone(), ..Look::default() };
        let theme = theme::themed(&look, look.worn(self.side), Tint::default());
        let t = ui.theme();
        let edge = if self.on { t.accent } else { t.border };
        let frame = ui.stack().w_fill().overflow_hidden().rounded(t.radius).border(1, edge);
        frame.children(|ui| theme_preview(ui, theme, theme::shelf(&look, &theme)));
    }

    /// Returns the button for the menu.
    fn words(&self, ui: &mut Ui<'_>) -> cpui::Response {
        let accent = ui.theme().accent;
        let row = ui.row().w_fill().px(space::SMALL).py(space::TIGHT).gap(space::SMALL).items_center();
        row.children(|ui| {
            if self.on {
                ui.icon(IconName::Check).text_color(accent);
            }
            ui.text(&self.theme.name).font_medium().truncate().w_fill();
            more_button(ui, &self.theme.name)
        })
    }

    fn menu(&self) -> Menu<ThemeEvent> {
        let mut menu = Menu::default();
        let free = !self.locked;
        menu.item("Use", ThemeEvent::Use).when(free && !self.on);
        if self.theme.own {
            menu.item("Change", ThemeEvent::Edit).when(free);
        }
        menu.item("Copy and change", ThemeEvent::Copy).when(free);
        if self.theme.own {
            menu.item("Rename…", ThemeEvent::Rename).when(free);
        }
        menu.item("Export…", ThemeEvent::Export);
        if self.theme.own {
            menu.line();
            menu.item("Delete", ThemeEvent::Delete).when(free).danger();
        }
        menu
    }
}
