//! Genres and artists to click on, and a field for artists that are not among them.

use cpui::{IconName, Ui};

use crate::components::chip::chip;
use crate::state::taste::{Liking, Taste};
use crate::theme::{grown, size, space};

pub enum LikeEvent {
    /// The user likes it, or no longer.
    Genre(String),
    Artist(String),
    /// The user typed this artist.
    Add(String),
    /// Ask YouTube Music for the artists with the typed name.
    Find,
}

/// `looking`: the artists are being asked for.
pub fn likes(ui: &mut Ui<'_>, taste: &Taste, liking: &mut Liking, looking: bool) -> Option<LikeEvent> {
    ui.heading("Genres");
    let genre = ui.key("genres", |ui| names(ui, &taste.known_genres, &[], &taste.genres));
    ui.heading("Artists");
    let found = liking.found.as_deref().unwrap_or_default();
    let artist = ui.key("artists", |ui| names(ui, &taste.known_artists, found, &taste.artists));
    if liking.found.as_ref().is_some_and(Vec::is_empty) {
        ui.text("YouTube Music has no artist with this name.").muted();
    }
    let typed = add_artist(ui, liking, looking);
    genre.map(LikeEvent::Genre).or(artist.map(LikeEvent::Artist)).or(typed)
}

/// A button for each name, pressed when it is `chosen`. Returns the one that was clicked.
fn names(ui: &mut Ui<'_>, known: &[String], found: &[String], chosen: &[String]) -> Option<String> {
    let mut all: Vec<&String> = Vec::new();
    for name in known.iter().chain(chosen).chain(found) {
        if !all.contains(&name) {
            all.push(name);
        }
    }
    let mut clicked = None;
    if !all.is_empty() {
        ui.flow().w_fill().gap(space::SMALL).children(|ui| {
            for name in all {
                if ui.key(name, |ui| chip(ui, name, chosen.contains(name))) {
                    clicked = Some(name.clone());
                }
            }
        });
    }
    clicked
}

fn add_artist(ui: &mut Ui<'_>, liking: &mut Liking, looking: bool) -> Option<LikeEvent> {
    let mut event = None;
    ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
        let label = "Name of an artist";
        let width = grown(&ui.theme(), size::INPUT_SEED);
        let field = ui.text_input(&mut liking.typed).placeholder(label).aria_label(label);
        let entered = field.w(width).submitted();
        let empty = liking.typed.trim().is_empty();
        let add = ui.button("Add").outline().disabled(empty).aria_label("Add the artist").clicked();
        if (entered || add) && !empty {
            event = Some(LikeEvent::Add(std::mem::take(&mut liking.typed).trim().to_owned()));
        }
        let look = ui.button("Look on YouTube Music").icon(IconName::Search).ghost();
        if look.disabled(empty || looking).clicked() {
            event = Some(LikeEvent::Find);
        }
    });
    ui.text("“Look on YouTube Music” tells it the name that you typed.").muted().text_sm().w_fill();
    event
}
