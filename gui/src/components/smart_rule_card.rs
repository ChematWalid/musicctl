//! A playlist that fills itself.

use cpui::{IconName, Ui};

use super::cover::cover;
use super::link_text::{Look, Words, link_text};
use super::menus::playlist::PlaylistMenu;
use super::menus::thing::rule_menu;
use super::more_button::{more_button, row_menu};
use super::play_cover::{CoverUse, cover_button};
use crate::state::asked::PlaylistAction;
use crate::state::covers::Art;
use crate::state::library::{Playlist, Source};
use crate::state::smart::Rule;
use crate::text::count_tracks;
use crate::theme::{size, space};

pub enum RuleEvent {
    /// Show the playlist.
    Open,
    Rebuild,
    Edit,
    Delete,
    /// Something asked of its playlist.
    Playlist(PlaylistAction),
}

/// `art` is the cover of the `playlist` that it filled. While `busy`, that is being filled.
pub fn smart_rule_card(
    ui: &mut Ui<'_>,
    rule: &Rule,
    playlist: Option<&Playlist>,
    art: &Art,
    busy: bool,
) -> Option<RuleEvent> {
    let mut event = None;
    let row = ui.row().w_fill().py(space::SMALL).gap(space::SMALL).items_center();
    let (more, row) = row.children_with_response(|ui| {
        event = picture(ui, rule, art);
        ui.column().w_fill().gap(space::HAIR).children(|ui| {
            ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
                event = name(ui, rule).or(event.take());
                ui.badge(rule.tracks.map_or("Not built yet".into(), count_tracks));
            });
            ui.text(rule.describe()).muted().text_sm().w_fill();
        });
        let built = rule.tracks.is_some();
        let mut button = |text: &str, icon, off, chosen| {
            let label = format!("{text} {}", rule.name);
            let button = ui.button(text).icon(icon).outline().small().disabled(off).aria_label(label);
            if button.clicked() {
                event = Some(chosen);
            }
        };
        let open = if built { "Open" } else { "Build and open" };
        button(open, IconName::Music, busy && !built, RuleEvent::Open);
        if built {
            button("Update now", IconName::Refresh, busy, RuleEvent::Rebuild);
        }
        button("Edit", IconName::Edit, false, RuleEvent::Edit);
        more_button(ui, &rule.name)
    });
    let menu = || match playlist {
        Some(playlist) => PlaylistMenu::of(playlist, busy).menu().map(&RuleEvent::Playlist),
        None => rule_menu(rule, busy),
    };
    row_menu(ui, &row, &more, menu).event.or(event)
}

/// The cover, which opens the playlist once there is one.
fn picture(ui: &mut Ui<'_>, rule: &Rule, art: &Art) -> Option<RuleEvent> {
    if rule.tracks.is_none() {
        cover(ui, art, &rule.name, size::COVER_ROW);
        return None;
    }
    let picture = (art, rule.name.as_str(), size::COVER_ROW);
    let button = cover_button(ui, picture, CoverUse::Open, &format!("Show {}", rule.name), false);
    button.clicked().then_some(RuleEvent::Open)
}

/// The name, which does the same.
fn name(ui: &mut Ui<'_>, rule: &Rule) -> Option<RuleEvent> {
    let to = rule.tracks.map(|_| Source::Playlist(rule.name.clone()));
    let look = Look::name(ui);
    let around = ui.column().items_start();
    let (opened, _) = around.children(|ui| link_text(ui, &[Words { text: rule.name.clone(), to }], look));
    opened.map(|_| RuleEvent::Open)
}
