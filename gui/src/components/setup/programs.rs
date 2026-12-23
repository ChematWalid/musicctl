//! The other programs that musicctl uses: which are there, and how to get the rest.

use cpui::{IconName, Ui};

use crate::state::setup::Program;
use crate::theme::{size, space};

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ProgramEvent {
    Copy(String),
    OpenPage(String),
    CheckAgain,
}

pub fn programs(ui: &mut Ui<'_>, programs: &[Program], busy: bool) -> Option<ProgramEvent> {
    let mut event = None;
    for program in programs {
        event = ui.key(&program.name, |ui| line(ui, program)).or(event);
    }
    let again = ui.button("Check again").icon(IconName::Refresh).outline().disabled(busy);
    if again.clicked() { Some(ProgramEvent::CheckAgain) } else { event }
}

fn line(ui: &mut Ui<'_>, program: &Program) -> Option<ProgramEvent> {
    let mut event = None;
    ui.row().w_fill().min_h(size::HIT).gap(space::MEDIUM).items_center().children(|ui| {
        let (icon, state) =
            if program.found { (IconName::Check, "found") } else { (IconName::Warning, "missing") };
        ui.icon(icon);
        ui.column().w_fill().children(|ui| {
            ui.text(format_args!("{}: {state}", program.name)).font_medium();
            ui.text(format_args!("For {}.", program.purpose)).muted().text_sm().w_fill();
            if !program.install.is_empty() {
                ui.text(&program.install).mono().text_sm().w_fill().selectable();
            }
        });
        if program.found {
            return;
        }
        if program.install.is_empty() {
            let page = ui.button("How to install it").icon(IconName::ExternalLink).outline();
            if page.aria_label(format_args!("How to install {}", program.name)).clicked() {
                event = Some(ProgramEvent::OpenPage(program.page.clone()));
            }
        } else {
            let copy = ui.button("Copy the command").icon(IconName::Copy).outline();
            if copy.aria_label(format_args!("Copy the command for {}", program.name)).clicked() {
                event = Some(ProgramEvent::Copy(program.install.clone()));
            }
        }
    });
    event
}
