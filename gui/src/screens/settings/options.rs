//! A group of settings, as `tarab config options` describes them.

use cpui::{FileDialog, Time, Ui};

use super::parts::{is_hidden, part};
use super::sought;
use crate::args;
use crate::components::problem::problem;
use crate::components::section::section;
use crate::components::setting_field::{SettingEvent, setting_field};
use crate::screens::previews;
use crate::state::config::Drafts;
use crate::state::model::Model;
use crate::state::options::{PathKind, Setting};
use crate::state::problem::Action;
use crate::state::remedy::remedy;
use crate::state::setting_groups::Group;
use crate::state::shared::Shared;
use crate::state::upkeep::orphans_command;
use crate::theme::size;

/// `time` is one for the playlist of each day that is not saved yet.
pub fn show(ui: &mut Ui<'_>, model: &mut Model, time: &mut Option<Time>, group: &Group) {
    ui.column().w_fill().max_w(size::FORM).children(|ui| {
        for it in &group.sections {
            if is_hidden(model, it) {
                continue;
            }
            ui.key(&it.title, |ui| {
                section(ui, &it.title, "", |ui| {
                    for name in &it.items {
                        ui.key(name, |ui| item(ui, model, time, name));
                    }
                });
            });
        }
    });
}

/// The setting or part `name`, if there is something to show of it.
fn item(ui: &mut Ui<'_>, model: &mut Model, time: &mut Option<Time>, name: &str) {
    let options = model.shared.options.value.as_ref();
    let is_setting = options.is_some_and(|options| options.get(name).is_some());
    if is_setting && options.is_some_and(|options| options.wanted(name).is_none()) {
        return;
    }
    sought::place(ui, model, &[name], |ui, model| {
        if is_setting {
            setting(ui, &mut model.shared, &mut model.settings.drafts, name);
        } else {
            part(ui, model, time, name);
        }
    });
}

fn setting(ui: &mut Ui<'_>, shared: &mut Shared, drafts: &mut Drafts, key: &str) {
    let Some(setting) = shared.options.value.as_ref().and_then(|options| options.wanted(key)) else { return };
    if let Some(event) = field(ui, shared, setting, drafts) {
        let setting = setting.clone();
        follow(ui, shared, &setting, event);
    }
}

fn field(ui: &mut Ui<'_>, shared: &Shared, setting: &Setting, drafts: &mut Drafts) -> Option<SettingEvent> {
    let event = setting_field(ui, setting, drafts);
    if let Some(wrong) = drafts.wrong.as_mut().filter(|wrong| wrong.why.setting == setting.key) {
        let place = ui.column().w_fill();
        let ((), place) = place.children_with_response(|ui| problem(ui, &wrong.why.text));
        if !std::mem::replace(&mut wrong.is_seen, true) {
            ui.scroll_into_view(&place);
        }
    }
    if let Some(sync) = sync_for(setting.action) {
        previews::show(ui, shared, &sync);
    }
    event
}

/// Does what was asked of `setting`.
fn follow(ui: &mut Ui<'_>, shared: &mut Shared, setting: &Setting, event: SettingEvent) {
    match event {
        SettingEvent::Set(value) => shared.save_setting(ui, setting, &value),
        SettingEvent::Choose => choose(ui, shared, setting),
        SettingEvent::Act(Action::MoveLibrary) => {
            shared.later(ui, |model, _| model.show_setting("folders"));
        }
        SettingEvent::Act(Action::EarlierDays) => {
            shared.later(ui, |model, ui| model.daily.offer_earlier(ui, &mut model.shared));
        }
        SettingEvent::Act(Action::Undo) => shared.undo_in(ui, vec![String::new()], "Redo"),
        SettingEvent::Act(action) => {
            if let Some(sync) = sync_for(action) {
                shared.preview(ui, &setting.label, sync);
            } else if let Some((_, command)) = remedy(action) {
                ui.trigger(command);
            }
        }
    }
}

fn choose(ui: &mut Ui<'_>, shared: &mut Shared, setting: &Setting) {
    let dialog = match setting.path {
        PathKind::Folder => FileDialog::open_folder(),
        _ => FileDialog::open_file(),
    };
    let setting = setting.clone();
    shared.choose(ui, dialog.title(setting.label.clone()), move |model, ui, chosen| {
        model.settings.drafts.texts.remove(&setting.key);
        model.shared.save_setting(ui, &setting, &chosen[0].to_string_lossy().into());
    });
}

/// The sync that `action` looks at.
fn sync_for(action: Action) -> Option<Vec<String>> {
    match action {
        Action::PreviewSync => Some(args!["sync"]),
        Action::PruneOrphans => Some(orphans_command()),
        _ => None,
    }
}
