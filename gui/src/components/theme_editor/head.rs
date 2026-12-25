//! Above the fields: the name of the theme, what is done with the draft, and which side is seen.

use cpui::Ui;

use crate::components::colour_field::focus_first;
use crate::components::problem::problem;
use crate::look::Side;
use crate::state::themes::{Checked, Draft};
use crate::theme::{grown, size, space};

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum HeadEvent {
    Save,
    /// Go on with it as a new theme.
    SaveAs,
    /// Leave the editor; the draft stays.
    Close,
}

/// `side` is the one that is seen. `ready`: nothing else is being changed. The name is the `first` that gets the keyboard.
pub fn editor_head(
    ui: &mut Ui<'_>,
    draft: &mut Draft,
    checked: &Checked,
    side: &mut Side,
    (ready, first): (bool, &mut bool),
) -> Option<HeadEvent> {
    let mut event = None;
    let named = draft.own || (!draft.name.trim().is_empty() && !checked.taken);
    let can_save = ready && named && (draft.is_changed() || !draft.own);
    ui.flow().w_fill().gap(space::SMALL).items_end().children(|ui| {
        if draft.own {
            ui.heading(format_args!("Change {}", draft.base));
        } else if name(ui, draft, checked, first) && can_save {
            event = Some(HeadEvent::Save);
        }
        if ui.button("Save").primary().disabled(!can_save).clicked() {
            event = Some(HeadEvent::Save);
        }
        if draft.own && ui.button("Save as…").outline().disabled(!ready).clicked() {
            event = Some(HeadEvent::SaveAs);
        }
        if ui.button("Close").outline().tooltip("What you changed is kept until you save it").clicked() {
            event = Some(HeadEvent::Close);
        }
        sides(ui, draft, side);
    });
    if !checked.unreadable.is_empty() || draft.keep {
        ui.checkbox(&mut draft.keep, "Keep my colours, also where they are hard to see");
    }
    if let Some(why) = &checked.problem {
        problem(ui, &why.text);
    }
    event
}

/// Which side is seen; for a theme with one, a button to add the other.
fn sides(ui: &mut Ui<'_>, draft: &mut Draft, side: &mut Side) {
    let Some(only) = draft.only_side() else {
        ui.segmented(side).aria_label("Which side you see and change").children(|g| {
            g.item(Side::Light, "Light");
            g.item(Side::Dark, "Dark");
        });
        return;
    };
    let other = if only == Side::Light { Side::Dark } else { Side::Light };
    let add = ui.button(format_args!("Add a {} side", other.name())).outline();
    if add.tooltip("The theme is for light and dark then").clicked() {
        draft.have_both_sides();
        *side = other;
    }
}

/// Returns whether Enter was pressed in it.
fn name(ui: &mut Ui<'_>, draft: &mut Draft, checked: &Checked, first: &mut bool) -> bool {
    let width = grown(&ui.theme(), size::INPUT_CHOICE);
    ui.column().w(width).children(|ui| {
        let field = ui.field("Name");
        let another = !checked.name.is_empty() && checked.name != draft.name.trim();
        let field = match another {
            true => field.description(format_args!("It will be called “{}”.", checked.name)),
            false => field,
        };
        let field = if checked.taken { field.error("There is a theme of that name already") } else { field };
        field.children(|ui| {
            let input = ui.text_input(&mut draft.name).aria_label("Name of the theme").w_fill().response();
            focus_first(ui, first, &input);
            input.submitted()
        })
    })
}
