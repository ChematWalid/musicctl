//! Turning the counting of what is played on and off, and how it is with it.

use cpui::{IconName, Ui};

use super::problem::problem_with_help;
use crate::state::counting::Service;
use crate::state::loaded::Loaded;
use crate::theme::space;

/// Every play on this computer, as a source of the statistics.
pub const ALL: &str = "all";
/// The plays that musicctl counts itself.
const COUNTED_HERE: &str = "mpris";
/// What the switch is called.
pub const COUNTING: &str = "Count what I listen to";

/// `players` are those whose plays are counted, `source` is where the statistics take theirs from. Returns whether it is to be on.
pub fn counting_settings(
    ui: &mut Ui<'_>,
    service: &Loaded<Service>,
    players: &[&str],
    source: &str,
    disabled: bool,
) -> Option<bool> {
    let known = service.value.as_ref();
    let mut on = known.is_some_and(|service| service.enabled);
    let switch = ui.switch(&mut on, COUNTING).disabled(disabled || known.is_none());
    let changed = switch.changed();
    let about = format!(
        "Notes what {} play, also while this window is closed. If you logged in to ListenBrainz or Last.fm, \
         your plays are sent there too.",
        players.join(", ")
    );
    ui.text(&about).muted().text_sm().w_fill();
    if let Some(error) = &service.error {
        problem_with_help(ui, error);
    }
    if let Some(service) = known {
        if state(ui, service, disabled) {
            return Some(true);
        }
        if (service.enabled || service.running) && ![ALL, COUNTED_HERE].contains(&source) {
            let hint = "The statistics use other plays now. To see these there, choose “All on this \
                        computer” below.";
            ui.text(hint).muted().text_sm().w_fill();
        }
    }
    changed.then_some(on)
}

/// How it is with `service`. Returns whether the user wants to start it again.
fn state(ui: &mut Ui<'_>, service: &Service, disabled: bool) -> bool {
    let mut stopped = false;
    let (icon, words) = match service {
        Service { running: true, .. } => (IconName::Success, "Counting now."),
        Service { enabled: false, .. } => (IconName::Info, "Not counting."),
        service if service.is_starting() => (IconName::Clock, "Starting…"),
        _ => {
            stopped = true;
            (IconName::Warning, "On, but it does not run.")
        }
    };
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        ui.icon(icon);
        ui.text(words).text_sm().w_fill();
    });
    stopped && ui.button("Start it again").outline().small().disabled(disabled).clicked()
}
