//! Where a rule is written.

use cpui::{IconName, Ui};

use crate::components::menus::known::Known;
use crate::components::problem::problem;
use crate::components::smart_rule_form::{Choices, rule_preview, smart_rule_form};
use crate::screens::stats::on_stats;
use crate::state::loaded::Loaded;
use crate::state::options::pairs;
use crate::state::shared::Shared;
use crate::state::smart::{Draft, Rule};
use crate::theme::{DISPLAY, size, space};

pub enum EditorEvent {
    Close,
    Save,
}

/// Shows `draft`; `rules` are the saved ones.
pub fn editor(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    draft: &mut Draft,
    rules: &[Rule],
) -> Option<EditorEvent> {
    draft.read_choices(ui, shared);
    draft.look(ui, shared);
    let taken = taken(shared, draft, rules);
    let event = head(ui, draft, taken.is_empty() && !shared.editing);
    if let Some(error) = &draft.error {
        problem(ui, error);
    }
    ui.text(draft.rule.describe()).muted().w_fill();
    let options = |names: &Loaded<Vec<String>>| {
        names.value.iter().flatten().map(|name| (name.clone(), name.clone())).collect()
    };
    let histories = shared.options.value.as_ref().and_then(|it| it.get("history.source"));
    let choices = Choices {
        playlists: shared.playlist_names(),
        genres: options(&draft.genres),
        artists: options(&draft.artists),
        histories: histories.map(|it| pairs(it.offered())).unwrap_or_default(),
    };
    ui.row().fill().gap(space::LARGE).children(|ui| {
        ui.scroll().fill().pr(space::LARGE).gap(space::MEDIUM).children(|ui| {
            smart_rule_form(ui, &mut draft.rule, draft.is_new.then_some(&taken), &choices);
        });
        ui.vertical_separator();
        let narrow = ui.window_size().0 < size::DETAILS_FROM;
        let width = if narrow { size::DETAILS_NARROW } else { size::DETAILS };
        ui.column().w(width).h_fill().gap(space::SMALL).children(|ui| {
            preview(ui, shared, draft);
        });
    });
    event
}

/// What the rule finds now.
fn preview(ui: &mut Ui<'_>, shared: &mut Shared, draft: &Draft) {
    let Shared { covers, playlists, likes, lyrics, .. } = &mut *shared;
    let known = Known { playlists: playlists.value.as_deref().unwrap_or_default(), likes, lyrics };
    let asked = rule_preview(ui, &draft.preview, known, |ui, label| {
        (covers.song(ui, label, size::COVER_ROW), covers.file_of(label))
    });
    if let Some(event) = asked {
        on_stats(ui, shared, event);
    }
}

/// Why a new rule cannot have its name; empty if it can.
fn taken(shared: &Shared, draft: &Draft, rules: &[Rule]) -> String {
    let name = draft.rule.name.trim();
    let same = |other: &str| draft.is_new && other.to_lowercase() == name.to_lowercase();
    if rules.iter().any(|rule| same(&rule.name)) {
        "There is a smart playlist of this name.".into()
    } else if shared.known_playlists().iter().any(|list| same(&list.name)) {
        "There is a playlist of this name. The rule would replace its songs.".into()
    } else {
        let refused = draft.refused.as_ref().filter(|(refused, _)| refused == name);
        refused.map(|(_, why)| why.clone()).unwrap_or_default()
    }
}

/// The title and the buttons beside it; `free` when the rule can be saved under its name.
fn head(ui: &mut Ui<'_>, draft: &mut Draft, free: bool) -> Option<EditorEvent> {
    let mut event = None;
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        let back = ui.button("Back").icon(IconName::ArrowLeft).icon_only().ghost().tooltip("Back");
        if back.clicked() {
            event = Some(EditorEvent::Close);
        }
        let title = if draft.is_new { "New smart playlist" } else { &draft.rule.name };
        ui.title(title).font(DISPLAY).font_bold().truncate().w_fill();
        let ready = free && !draft.rule.name.trim().is_empty();
        let save = ui.button("Save and build").icon(IconName::Check).primary().disabled(!ready);
        if save.clicked() {
            event = Some(EditorEvent::Save);
            draft.error = None;
        }
    });
    event
}
