//! The left part of the bar: the song and the list that it comes from.

use cpui::accesskit::Role;
use cpui::{Font, IconName, Ui};

use super::{PlayerEvent, stop_menu};
use crate::components::cover::cover;
use crate::components::cut_text::cut_text;
use crate::components::link_text::{Look, playing_artists};
use crate::components::pressable::Pressable;
use crate::components::song_names::title_and_artists;
use crate::state::client::Playback;
use crate::state::covers::Art;
use crate::state::library::Source;
use crate::theme::{size, space};

/// A press anywhere on it opens Now playing, and one on an artist or the name of the list `from` opens that.
pub fn track(ui: &mut Ui<'_>, now: &Playback, art: &Art, from: Option<&Source>) -> Option<PlayerEvent> {
    let title = now.title.as_deref().or(now.player.as_deref()).filter(|_| now.has_song());
    let mut event = None;
    let area = Pressable {
        role: Role::Button,
        name: "Now playing",
        about: title.unwrap_or("Nothing is playing"),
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
                } else if let Some(from) = from {
                    event = list_name(ui, from).or(event.take());
                }
            });
            ui.icon(IconName::ChevronUp).size(size::PIN);
        });
    });
    ui.tooltip(&pressed.whole, "Cover and lyrics");
    let stop = stop_menu(ui, &pressed.whole, now);
    stop.or(event).or(pressed.used.then_some(PlayerEvent::Lyrics))
}

/// "from Gym", which opens it.
fn list_name(ui: &mut Ui<'_>, from: &Source) -> Option<PlayerEvent> {
    let name = match from {
        Source::Library => "the library".to_owned(),
        Source::Playlist(_) | Source::Artist(_) | Source::Album { .. } => from.title(),
        Source::Search(words) | Source::Within { words, .. } => format!("“{words}”"),
    };
    let (words, label) = (format!("from {name}"), format!("Open {name}"));
    let link = Pressable { role: Role::Link, name: &label, about: "", height: size::LINE, chosen: false };
    let pressed = link.show(ui, |ui| {
        let font = Font::ui(ui.theme().font_size_sm);
        ui.column().w_fill().h(size::LINE).justify_center().items_start().children(|ui| {
            cut_text(ui, &words, font, |text| text.muted().text_sm());
        });
    });
    pressed.used.then(|| PlayerEvent::Open(from.clone()))
}
