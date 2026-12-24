//! What a playlist without songs says.

use cpui::{IconName, Ui};

use super::empty::empty_with;
use crate::theme::space;

/// How songs get into a playlist.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Filling {
    /// Choose from those that are there.
    Library,
    /// Download one.
    Song,
    /// Change what the rule looks for.
    Rule,
}

/// The first one is what most people want.
const BY_HAND: [(Filling, &str, IconName); 2] = [
    (Filling::Library, "Choose from the library", IconName::Music),
    (Filling::Song, "Add a song by name or link", IconName::Download),
];
const BY_RULE: [(Filling, &str, IconName); 1] = [(Filling::Rule, "Change its rule", IconName::Edit)];

/// `smart`: only its rule fills it.
pub fn empty_playlist(ui: &mut Ui<'_>, smart: bool) -> Option<Filling> {
    let (title, about, ways) = if smart {
        ("No song fits its rule yet", "It fills itself as soon as a song does.", &BY_RULE[..])
    } else {
        ("This playlist is empty", "In the library, select songs, then “Add to…”.", &BY_HAND[..])
    };
    let mut chosen = None;
    empty_with(ui, IconName::Music, title, about, |ui| {
        ui.flow().w_fill().gap(space::SMALL).justify_center().children(|ui| {
            for (i, (way, name, icon)) in ways.iter().enumerate() {
                let button = ui.button(*name).icon(*icon);
                if (if i == 0 { button.primary() } else { button.outline() }).clicked() {
                    chosen = Some(*way);
                }
            }
        });
    });
    chosen
}
