//! The other programs that Tarab uses: a page of its own, at any time after the first start.

use cpui::{IconName, Ui};

use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::components::setup::programs::{ProgramEvent, programs};
use crate::state::picked::copy;
use crate::state::setup::{Found, Setup};
use crate::state::shared::Shared;
use crate::theme::{size, space};

pub fn show(ui: &mut Ui<'_>, shared: &mut Shared, setup: &mut Setup) {
    setup.read(ui, shared);
    header(
        ui,
        shared.here.back.as_deref(),
        "Programs",
        "What Tarab uses to play, download and convert music.",
    );
    let page = ui.scroll().fill().gap(space::LARGE).pr(space::MEDIUM);
    let ((), area) = page.children_with_response(|ui| {
        loaded(ui, &setup.now, |_, _| {});
        let Some(found) = setup.now.value.clone() else { return };
        ui.column().w_fill().max_w(size::FORM).gap(space::LARGE).children(|ui| {
            content(ui, shared, setup, &found);
        });
    });
    if setup.now.value.is_some() {
        shared.here.scrolled.keep(ui, &area);
    }
}

/// What a program is for that is installed from here.
const SETTING_UP: &str = "Setting up Tarab";

/// Which programs are there, and what to do about the rest: for this page and for the guide.
pub fn content(ui: &mut Ui<'_>, shared: &mut Shared, setup: &mut Setup, found: &Found) {
    let mut missing = found.programs.iter().filter(|program| !program.found).peekable();
    let about = if missing.peek().is_none() {
        "All programs that Tarab uses are here."
    } else if missing.all(|program| program.installs) {
        "Some things need other programs, which you can install here. All the rest works without them."
    } else {
        "Some things need other programs. Run their commands one after the other, each in a new terminal, then \
         check again. All the rest works without them."
    };
    ui.text(about).w_fill();
    setup.follow_programs(ui);
    if setup.can_play_wanted()
        && ui.button("Play what you chose").icon(IconName::Play).primary().large().clicked()
    {
        shared.later(ui, |model, ui| model.play_wanted(ui));
    }
    let installing = shared.waiting.holds(SETTING_UP);
    match programs(ui, &found.programs, setup.now.loading, installing) {
        Some(ProgramEvent::Install(name)) => shared.later(ui, |model, ui| {
            model.wait_for_program(ui, name, SETTING_UP.into(), Vec::new(), |model, _, _, _| {
                model.setup.now.reload();
            });
        }),
        Some(ProgramEvent::Copy(command)) => copy(ui, &command, "Copied the command"),
        Some(ProgramEvent::OpenPage(page)) => shared.open_url(ui, page),
        Some(ProgramEvent::CheckAgain) => shared.later(ui, |model, ui| model.check_programs(ui)),
        None => {}
    }
}
