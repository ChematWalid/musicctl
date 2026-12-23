//! Turning the counting of what is played on and off, and how it is with it.

use cpui::{IconName, Ui};

use super::problem::problem;
use crate::state::counting::Service;
use crate::state::loaded::Loaded;
use crate::theme::space;

/// The plays that musicctl counts itself, as `history.source` has it.
pub const COUNTED_HERE: &str = "mpris";

/// `source` is where the statistics take their plays from. Returns whether it is to be on.
pub fn counting_settings(
    ui: &mut Ui<'_>,
    service: &Loaded<Service>,
    source: &str,
    disabled: bool,
) -> Option<bool> {
    let known = service.value.as_ref();
    let mut on = known.is_some_and(|service| service.enabled);
    let switch = ui.switch(&mut on, "Count what I listen to").disabled(disabled || known.is_none());
    let changed = switch.changed();
    let about = "Notes what mpv, VLC, Audacious and cliamp play, also while this window is closed. If you \
                 logged in to ListenBrainz or Last.fm, your plays are sent there too.";
    ui.text(about).muted().text_sm().w_fill();
    if let Some(error) = &service.error {
        problem(ui, error);
    }
    if let Some(service) = known {
        state(ui, service);
        if (service.enabled || service.running) && source != COUNTED_HERE {
            let hint = "The statistics use other plays now. To see these there, choose “Counted by \
                        musicctl” below.";
            ui.text(hint).muted().text_sm().w_fill();
        }
    }
    changed.then_some(on)
}

fn state(ui: &mut Ui<'_>, service: &Service) {
    let (icon, words) = match service {
        Service { elsewhere: true, enabled: true, .. } => (
            IconName::Success,
            "Counting now, by a “musicctl watch” that you started yourself. This one waits until that ends.",
        ),
        Service { elsewhere: true, .. } => {
            (IconName::Success, "Counting now, by a “musicctl watch” that you started yourself.")
        }
        Service { running: true, .. } => (IconName::Success, "Counting now."),
        Service { enabled: false, .. } => (IconName::Info, "Not counting."),
        service if service.is_starting() => (IconName::Clock, "Starting…"),
        _ => (
            IconName::Warning,
            "On, but it does not run. In a terminal, “journalctl --user -u musicctl-watch” says why.",
        ),
    };
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        ui.icon(icon);
        ui.text(words).text_sm().w_fill();
    });
    if service.own {
        let words = "You wrote this service yourself: it is only turned on and off here, never changed.";
        ui.text(words).muted().text_sm().w_fill();
    }
}
