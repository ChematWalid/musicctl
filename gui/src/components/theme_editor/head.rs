//! Above the fields: the name of the theme, what is done with the draft, and which side is seen.

use cpui::Ui;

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
    /// Change what is hard to read.
    Correct,
}

/// `side` is the one that is seen. `ready`: nothing else is being changed.
pub fn editor_head(
    ui: &mut Ui<'_>,
    draft: &mut Draft,
    checked: &Checked,
    side: &mut Side,
    ready: bool,
) -> Option<HeadEvent> {
    let mut event = None;
    let named = draft.own || (!draft.name.trim().is_empty() && !checked.taken);
    let mut enter = false;
    if draft.own {
        ui.heading(format_args!("Change {}", draft.base));
    } else {
        ui.heading(format_args!("A copy of {}", draft.base));
        enter = name(ui, draft, checked);
    }
    ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
        let can_save = ready && named && (draft.is_changed() || !draft.own);
        let save = ui.button("Save").primary().disabled(!can_save).clicked();
        event = (save || (enter && can_save)).then_some(HeadEvent::Save);
        if draft.own && ui.button("Save as…").outline().disabled(!ready).clicked() {
            event = Some(HeadEvent::SaveAs);
        }
        if ui.button("Close").outline().tooltip("What you changed is kept until you save it").clicked() {
            event = Some(HeadEvent::Close);
        }
        ui.segmented(side).aria_label("Which side you see and change").children(|g| {
            g.item(Side::Light, "Light");
            g.item(Side::Dark, "Dark");
        });
        if !checked.unreadable.is_empty() && ui.button("Make it readable").outline().clicked() {
            event = Some(HeadEvent::Correct);
        }
    });
    event
}

/// Returns whether Enter was pressed in it.
fn name(ui: &mut Ui<'_>, draft: &mut Draft, checked: &Checked) -> bool {
    let another = !checked.name.is_empty() && checked.name != draft.name.trim();
    let about = if another { format!("It will be called “{}”.", checked.name) } else { String::new() };
    let field = ui.field("Name").description(about);
    let field = if checked.taken { field.error("There is a theme of that name already") } else { field };
    field.children(|ui| {
        let width = grown(&ui.theme(), size::INPUT_CHOICE);
        ui.text_input(&mut draft.name).aria_label("Name of the theme").w(width).submitted()
    })
}
