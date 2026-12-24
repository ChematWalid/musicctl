//! The settings that `musicctl config options` describes, and those that the window keeps itself.

use cpui::{FileDialog, Time, Ui};

use crate::args;
use crate::components::counting_settings::{ALL, counting_settings};
use crate::components::daily_settings::{DailyChange, daily_settings};
use crate::components::loaded::loaded;
use crate::components::offer_counting::no_counting;
use crate::components::problem::problem;
use crate::components::setting_field::{SettingEvent, setting_field};
use crate::screens::previews;
use crate::state::config::Drafts;
use crate::state::counting::Counting;
use crate::state::daily::Daily;
use crate::state::options::{Options, PathKind, Setting};
use crate::state::problem::Action;
use crate::state::remedy::remedy;
use crate::state::shared::Shared;
use crate::state::upkeep::orphans_command;
use crate::state::window::WhenClosed;
use crate::theme::{grown, size, space};

/// The group with this one begins with what [`counting_settings`] shows.
const HISTORY_SOURCE: &str = "history.source";
/// The group with this one begins with what [`daily_settings`] shows.
const DAILY_SIZE: &str = "recommend.daily_size";
const COUNTED_PLAYERS: &str = "watch.players";

/// What the window keeps itself.
pub fn window_options(ui: &mut Ui<'_>, when_closed: &mut Option<WhenClosed>) {
    let choices = [
        (None, "Ask while music plays"),
        (Some(WhenClosed::Stop), "Stop the music"),
        (Some(WhenClosed::Keep), "Keep playing"),
    ];
    ui.column().w_fill().max_w(size::FORM).gap(space::LARGE).children(|ui| {
        ui.heading("The GUI");
        let label = "When the GUI closes";
        let field = ui.field(label).description("About music that you started here.");
        field.children(|ui| {
            let width = grown(&ui.theme(), size::INPUT_CHOICE);
            ui.select(when_closed, &choices).aria_label(label).w(width);
        });
    });
}

/// What the settings are about besides the config file.
pub struct Around<'a> {
    pub daily: &'a mut Daily,
    pub counting: &'a mut Counting,
    /// One for the playlist of each day that is not saved yet.
    pub time: &'a mut Option<Time>,
}

/// What the user changed.
enum Changed {
    Setting(Box<Setting>, SettingEvent),
    Daily(DailyChange),
    Counting(bool),
}

/// The usual settings, or the `advanced` ones. Returns whether the user wants to move the library.
pub fn show(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    drafts: &mut Drafts,
    mut around: Around<'_>,
    advanced: bool,
) -> bool {
    around.counting.follow(ui, shared);
    let slot = std::mem::take(&mut shared.options);
    let mut changed = None;
    loaded(ui, &slot, |ui, options| {
        ui.column().w_fill().max_w(size::FORM).gap(space::LARGE).children(|ui| {
            for (title, settings) in options.groups(advanced) {
                ui.heading(title);
                if !advanced {
                    changed = head(ui, options, &settings, shared.editing, &mut around).or(changed.take());
                }
                for setting in settings {
                    let event = ui.key(&setting.key, |ui| field(ui, shared, setting, drafts));
                    changed = event
                        .map(|event| Changed::Setting(Box::new(setting.clone()), event))
                        .or(changed.take());
                }
            }
        });
    });
    shared.options = slot;
    match changed {
        Some(Changed::Daily(DailyChange::On(at))) => around.daily.turn_on(ui, shared, at),
        Some(Changed::Daily(DailyChange::Off)) => around.daily.turn_off(ui, shared),
        Some(Changed::Counting(on)) => around.counting.switch(ui, shared, on),
        Some(Changed::Setting(setting, event)) => return follow(ui, shared, &setting, event),
        None => {}
    }
    false
}

/// All settings of the group `name`.
pub fn group(ui: &mut Ui<'_>, shared: &mut Shared, drafts: &mut Drafts, name: &str) {
    let slot = std::mem::take(&mut shared.options);
    let mut changed = None;
    loaded(ui, &slot, |ui, options| {
        for setting in options.group(name) {
            let event = ui.key(&setting.key, |ui| field(ui, shared, setting, drafts));
            changed = event.map(|event| (setting.clone(), event)).or(changed.take());
        }
    });
    shared.options = slot;
    if let Some((setting, event)) = changed {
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

/// What a group begins with that is no key of the config file.
fn head(
    ui: &mut Ui<'_>,
    options: &Options,
    settings: &[&Setting],
    busy: bool,
    Around { daily, counting, time }: &mut Around<'_>,
) -> Option<Changed> {
    let has = |key: &str| settings.iter().find(|setting| setting.key == key);
    if has(DAILY_SIZE).is_some() {
        return daily_settings(ui, daily, time).map(Changed::Daily);
    }
    let source = has(HISTORY_SOURCE)?;
    if daily.without_timer() {
        no_counting(ui);
        return None;
    }
    let source = source.value.as_str().unwrap_or(ALL);
    let players = options.get(COUNTED_PLAYERS).map(Setting::offered).unwrap_or_default();
    let players: Vec<_> = players.into_iter().map(|player| player.label.as_str()).collect();
    counting_settings(ui, &counting.service, &players, source, busy).map(Changed::Counting)
}

/// Does what was asked of `setting`. Returns whether the user wants to move the library.
fn follow(ui: &mut Ui<'_>, shared: &mut Shared, setting: &Setting, event: SettingEvent) -> bool {
    match event {
        SettingEvent::Set(value) => shared.save_setting(ui, setting, &value),
        SettingEvent::Choose => choose(ui, shared, setting),
        SettingEvent::Act(Action::MoveLibrary) => return true,
        SettingEvent::Act(Action::EarlierDays) => {
            shared.later(ui, |model, ui| model.daily.offer_earlier(ui, &mut model.shared));
        }
        SettingEvent::Act(Action::Undo) => shared.undo_in(ui, String::new(), "Redo"),
        SettingEvent::Act(action) => {
            if let Some(sync) = sync_for(action) {
                shared.preview(ui, &setting.label, sync);
            } else if let Some((_, command)) = remedy(action) {
                ui.trigger(command);
            }
        }
    }
    false
}

fn choose(ui: &mut Ui<'_>, shared: &mut Shared, setting: &Setting) {
    let dialog = match setting.path {
        PathKind::Folder => FileDialog::open_folder(),
        _ => FileDialog::open_file(),
    };
    let setting = setting.clone();
    shared.choose(ui, dialog.title(setting.label.clone()), move |model, ui, chosen| {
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
