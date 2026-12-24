//! Fields to choose playlists in: the one that songs go to, which may be new, and those that they come from.

use cpui::{Response, Sizing, Ui};

use crate::state::library::Playlist;
use crate::text::shortened;

/// File systems have no room for more (`MAX_NAME_BYTES` in `musicctl/ops/playlists.py`).
const LONGEST_NAME: usize = 200;
/// The fields do not shorten what they show.
const SHOWN: usize = 30;

/// The playlist that songs go to: one that is filled by hand, or a new one by its name.
///
/// Returns whether Enter was pressed in it when there was nothing to choose from.
pub fn playlist_target(ui: &mut Ui<'_>, name: &mut String, playlists: &[Playlist]) -> bool {
    let refusal = refusal(name, playlists);
    let field = ui.field("Playlist").when(refusal.is_some(), |it| it.error(refusal.unwrap_or_default()));
    field.children(|ui| {
        if playlists.is_empty() {
            let input = ui.text_input(name).placeholder("Name of a new playlist").aria_label("Playlist");
            return input.w_fill().submitted();
        }
        let open = playlists.iter().filter(|playlist| playlist.refusal().is_none());
        let mut options: Vec<_> = open.map(|playlist| option(&playlist.name)).collect();
        if !name.is_empty() && !options.iter().any(|(known, _)| known == name) {
            options.push((name.clone(), format!("{} (new)", shortened(name, SHOWN))));
        }
        let mut created = None;
        ui.combobox(name, &options)
            .creatable(&mut created)
            .placeholder("Choose one, or type a new name")
            .aria_label("Playlist")
            .w_fill();
        if let Some(typed) = created {
            *name = called(playlists, &typed).map_or(typed, |known| known.name.clone());
        }
        false
    })
}

/// Why songs cannot go to the playlist `name`; `None` if they can, or while there is no name.
pub fn refusal(name: &str, playlists: &[Playlist]) -> Option<&'static str> {
    if name.is_empty() {
        None
    } else if name.trim_matches([' ', '.']).is_empty() {
        Some("A name needs a letter or a number.")
    } else if name.len() > LONGEST_NAME {
        Some("This name is too long.")
    } else {
        called(playlists, name)?.refusal()
    }
}

/// musicctl takes no two names that differ only in their case.
fn called<'a>(playlists: &'a [Playlist], name: &str) -> Option<&'a Playlist> {
    let same = |playlist: &&Playlist| playlist.name.to_lowercase() == name.trim().to_lowercase();
    playlists.iter().find(same)
}

/// Some of `playlists`, all of which are there: `label` says what for, `none` what it means to choose none.
///
/// A chosen one that is gone stays to be seen, as it would be used all the same.
pub fn playlist_sources(
    ui: &mut Ui<'_>,
    label: &str,
    none: &str,
    names: &mut Vec<String>,
    playlists: &[String],
    width: impl Into<Sizing>,
) -> Response {
    let mut options: Vec<_> = playlists.iter().map(|name| option(name)).collect();
    if !playlists.is_empty() {
        let gone = names.iter().filter(|name| !playlists.contains(name));
        options.extend(gone.map(|name| (name.clone(), format!("{} (gone)", shortened(name, SHOWN)))));
    }
    let none = if playlists.is_empty() { "No playlists yet" } else { none };
    let nothing = options.is_empty();
    let field = ui.multi_combobox(names, &options).placeholder(none).aria_label(label);
    field.w(width).disabled(nothing).response()
}

fn option(name: &str) -> (String, String) {
    (name.to_owned(), shortened(name, SHOWN))
}
