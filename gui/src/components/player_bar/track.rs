//! The left part of the bar: the song and the list that it comes from.

use cpui::accesskit::Role;
use cpui::{Font, IconName, Ui};

use super::PlayerEvent;
use crate::components::cover::cover;
use crate::components::cut_text::cut_text;
use crate::components::link_text::{Look, playing_artists};
use crate::components::menus::player::{PlayingMenu, list_name};
use crate::components::menus::{Spot, menu_on};
use crate::components::pressable::Pressable;
use crate::components::song_names::title_and_artists;
use crate::state::covers::Art;
use crate::state::library::Source;
use crate::theme::{grown, growth, size, space};

/// A press anywhere on it opens Now playing, or closes it when it is `open`, and one on an artist or the name of the list opens that.
pub fn track(ui: &mut Ui<'_>, art: &Art, menu: &PlayingMenu<'_>, open: bool) -> Option<PlayerEvent> {
    let PlayingMenu { now, from, .. } = *menu;
    let title = now.title.as_deref().or(now.player.as_deref()).filter(|_| now.has_song());
    let mut event = None;
    let shown = title.unwrap_or("Nothing is playing");
    let about = if open { format!("{shown}. Press again to close.") } else { shown.to_owned() };
    let area = Pressable {
        role: Role::Button,
        name: "Now playing",
        about: &about,
        height: size::PLAYER_TRACK,
        chosen: false,
    };
    let pressed = area.show(ui, |ui| {
        let row = ui.row().fill().px(space::TIGHT).gap(space::MEDIUM).items_center();
        row.children(|ui| {
            let Some(title) = title else {
                ui.text("Nothing is playing").muted().w_fill();
                return;
            };
            cover(ui, art, now.cover_name().unwrap_or(title), size::COVER_PLAYER);
            ui.column().w_fill().gap(space::HAIR).items_start().children(|ui| {
                let small = Look::small(ui);
                let (opened, _) = title_and_artists(ui, title, &playing_artists(now), small, false);
                event = opened.map(PlayerEvent::Open);
                if now.preview {
                    ui.badge("Preview")
                        .primary()
                        .tooltip("Not in your library. Stop goes back to your music.");
                } else if let Some(from) = from.filter(|_| has_third_line(ui)) {
                    event = list_link(ui, from).or(event.take());
                }
            });
            ui.icon(if open { IconName::ChevronDown } else { IconName::ChevronUp }).size(size::PIN);
        });
    });
    ui.tooltip(&pressed.whole, if open { "Close cover and lyrics" } else { "Cover and lyrics" });
    let asked = menu_on(ui, Spot::with_keys(&pressed.whole, &pressed.keys), || menu.menu()).event;
    asked.or(event).or(pressed.used.then_some(PlayerEvent::Lyrics))
}

/// With large text there is only room for the title and the artists; the menu leads to the list too.
fn has_third_line(ui: &Ui<'_>) -> bool {
    size::TWO_LINES * growth(&ui.theme()) + link_height(ui) <= size::PLAYER_TRACK + space::SMALL
}

/// As much as its text needs, and not less than what is easily hit.
fn link_height(ui: &Ui<'_>) -> f32 {
    grown(&ui.theme(), size::LINE).max(size::HIT_LINE)
}

/// "from Gym", which opens it.
fn list_link(ui: &mut Ui<'_>, from: &Source) -> Option<PlayerEvent> {
    let name = list_name(from);
    let (words, label) = (format!("from {name}"), format!("Open {name}"));
    let height = link_height(ui);
    let link = Pressable { role: Role::Link, name: &label, about: "", height, chosen: false };
    let pressed = link.show(ui, |ui| {
        let font = Font::ui(ui.theme().font_size_sm);
        ui.column().w_fill().h(height).justify_center().items_start().children(|ui| {
            cut_text(ui, &words, font, |text| text.muted().text_sm());
        });
    });
    pressed.used.then(|| PlayerEvent::Open(from.clone()))
}
