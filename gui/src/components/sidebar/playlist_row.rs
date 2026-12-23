//! A playlist in the sidebar.

use cpui::accesskit::Role;
use cpui::{Font, FontWeight, Ui};

use super::SidebarForm;
use super::nav_item::{name_beside, open_bar};
use crate::components::cover::cover_with;
use crate::components::cut_text::is_cut;
use crate::components::playing_glow::playing_glow;
use crate::components::playing_mark::playing_mark;
use crate::components::pressable::{Pressable, Pressed};
use crate::state::covers::Art;
use crate::state::library::Playlist;
use crate::theme::{size, space};

pub struct PlaylistRow<'a> {
    pub playlist: &'a Playlist,
    pub art: &'a Art,
    /// Its songs are what the window shows.
    pub open: bool,
    /// Whether it plays or is paused; `None` if it is not in the player.
    pub playing: Option<bool>,
    /// Its menu is open.
    pub lit: bool,
}

impl PlaylistRow<'_> {
    pub fn show(&self, ui: &mut Ui<'_>, form: SidebarForm) -> Pressed {
        match form {
            SidebarForm::Full(_) => self.wide(ui),
            SidebarForm::Rail => self.only_cover(ui),
        }
    }

    fn link<'b>(&'b self, about: &'b str) -> Pressable<'b> {
        let (name, height) = (&self.playlist.name, size::SIDEBAR_ROW);
        Pressable { role: Role::Link, name, about, height, chosen: self.open || self.lit }
    }

    fn only_cover(&self, ui: &mut Ui<'_>) -> Pressed {
        let pressed = self.link(&self.about()).show(ui, |ui| {
            ui.row().w_fill().h(size::SIDEBAR_ROW).center().children(|ui| self.cover(ui));
            if self.open {
                open_bar(ui);
            }
        });
        name_beside(ui, &pressed.whole, &self.playlist.name);
        pressed
    }

    fn wide(&self, ui: &mut Ui<'_>) -> Pressed {
        let mut cut = false;
        let pressed = self.link(&self.about()).show(ui, |ui| {
            let row = ui.row().w_fill().h(size::SIDEBAR_ROW).px(space::TIGHT).gap(space::SMALL);
            row.items_center().children(|ui| {
                self.cover(ui);
                ui.column().w_fill().items_start().children(|ui| cut = self.name(ui));
                ui.text(self.playlist.tracks).muted().text_sm().tabular_nums(true);
            });
        });
        if cut {
            ui.tooltip(&pressed.whole, &self.playlist.name);
        }
        pressed
    }

    fn cover(&self, ui: &mut Ui<'_>) {
        playing_glow(ui, size::COVER_SIDEBAR, self.playing, |ui| {
            cover_with(ui, self.art, &self.playlist.name, size::COVER_SIDEBAR, "", |ui| {
                if let Some(playing) = self.playing {
                    playing_mark(ui, size::COVER_SIDEBAR, playing);
                }
            });
        });
    }

    /// Returns whether it is too long for the row.
    fn name(&self, ui: &mut Ui<'_>) -> bool {
        let strong = self.open || self.playing.is_some();
        let (accent, size) = (ui.theme().accent, ui.theme().font_size);
        let weight = if strong { FontWeight::MEDIUM } else { FontWeight::NORMAL };
        let cut = is_cut(ui, &self.playlist.name, Font::ui(size).weight(weight));
        let name = ui.text(&self.playlist.name).truncate().when(strong, |name| name.font_medium());
        name.when(self.playing.is_some(), |name| name.text_color(accent));
        cut
    }

    /// Its state, in words.
    fn about(&self) -> String {
        let playing = self.playing.map(|playing| if playing { "Playing" } else { "Paused" });
        [self.open.then_some("Open now"), playing].into_iter().flatten().collect::<Vec<_>>().join(", ")
    }
}
