//! Asks at which place of a playlist songs go.

use cpui::Ui;

use super::dialogs::staying_buttons;
use super::own_keys::take_keys;
use super::playlist_field::{playlist_target, refusal};
use super::problem::problem;
use crate::state::library::Playlist;
use crate::state::placing::{At, PLACE, Placing};
use crate::theme::space;

/// `playlists` are those that the songs can go to. Returns whether the user confirmed it.
pub fn place_form(
    ui: &mut Ui<'_>,
    form: &mut Placing,
    playlists: &[Playlist],
    (busy, refused): (bool, Option<&str>),
) -> bool {
    let does = if form.leaves().is_some() { "Move" } else { "Add" };
    let mut confirmed = false;
    ui.dialog(PLACE).title(format_args!("{does} {}", form.name())).children(|ui| {
        take_keys();
        playlist_target(ui, &mut form.into, playlists);
        place(ui, form);
        let failed = form.songs.error.as_ref().map(|error| error.text.as_str());
        if let Some(why) = refused.or(failed) {
            problem(ui, why);
        }
        let known = !form.into.trim().is_empty() && refusal(&form.into, playlists).is_none();
        confirmed = staying_buttons(ui, PLACE, does, known && form.position().is_some() && !busy);
    });
    confirmed
}

/// The ends, and the songs between which there is room. To choose a song chooses that way too.
fn place(ui: &mut Ui<'_>, form: &mut Placing) {
    let songs = form.songs.value.as_deref().unwrap_or_default();
    ui.column().w_fill().gap(space::SMALL).children(|ui| {
        ui.radio_group(&mut form.at).aria_label("Place").children(|group| {
            group.item(At::Top, "At the top");
            group.item(At::Bottom, "At the bottom");
            group.item(At::Behind, "Behind a song").disabled(songs.is_empty());
        });
        let before = form.behind;
        let field = ui.combobox(&mut form.behind, songs).placeholder("Find a song of this playlist");
        field.aria_label("Behind which song").w_fill().disabled(songs.is_empty());
        if form.behind != before {
            form.at = At::Behind;
        }
    });
}
