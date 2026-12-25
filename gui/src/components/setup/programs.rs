//! The other programs that musicctl uses: which are there, and how to get the rest.

use cpui::{IconName, Ui};

use crate::state::setup::Program;
use crate::theme::{size, space};

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ProgramEvent {
    /// The one with this name.
    Install(String),
    Copy(String),
    OpenPage(String),
    CheckAgain,
}

/// `busy` while it looks which are there, `installing` while one is offered or installed.
pub fn programs(ui: &mut Ui<'_>, programs: &[Program], busy: bool, installing: bool) -> Option<ProgramEvent> {
    let mut event = None;
    for program in programs {
        event = ui.key(&program.name, |ui| line(ui, program, installing)).or(event);
    }
    let again = ui
        .button(if busy { "Checking…" } else { "Check again" })
        .icon(IconName::Refresh)
        .outline()
        .disabled(busy);
    if again.clicked() { Some(ProgramEvent::CheckAgain) } else { event }
}

fn line(ui: &mut Ui<'_>, program: &Program, installing: bool) -> Option<ProgramEvent> {
    let mut event = None;
    ui.row().w_fill().min_h(size::HIT).gap(space::MEDIUM).items_center().children(|ui| {
        let (icon, state) =
            if program.found { (IconName::Check, "found") } else { (IconName::Warning, "missing") };
        ui.icon(icon);
        ui.column().w_fill().children(|ui| {
            ui.text(format_args!("{}: {state}", program.title)).font_medium();
            ui.text(format_args!("For {}.", program.purpose)).muted().text_sm().w_fill();
            if !program.installs {
                event = steps(ui, &program.steps).map(ProgramEvent::Copy);
            }
        });
        if program.found {
            event = update(ui, program);
        } else if program.installs {
            let install = ui.button("Install").icon(IconName::Download).outline().disabled(installing);
            if install.aria_label(format_args!("Install {}", program.title)).clicked() {
                event = Some(ProgramEvent::Install(program.name.clone()));
            }
        } else if program.steps.is_empty() {
            let page = ui.button("How to install it").icon(IconName::ExternalLink).outline();
            if page.aria_label(format_args!("How to install {}", program.title)).clicked() {
                event = Some(ProgramEvent::OpenPage(program.page.clone()));
            }
        }
    });
    event
}

fn update(ui: &mut Ui<'_>, program: &Program) -> Option<ProgramEvent> {
    let command = program.update.as_deref()?;
    let (name, icon, event) = if command.is_empty() {
        ("How to update it", IconName::ExternalLink, ProgramEvent::OpenPage(program.page.clone()))
    } else {
        ("Copy the command to update", IconName::Copy, ProgramEvent::Copy(command.to_owned()))
    };
    let button = ui.button(name).icon(icon).ghost();
    button.aria_label(format_args!("{name}: {}", program.title)).clicked().then_some(event)
}

/// Each command with its own button. Returns the one to copy.
pub fn steps(ui: &mut Ui<'_>, steps: &[String]) -> Option<String> {
    let mut event = None;
    for (i, step) in steps.iter().enumerate() {
        ui.key(i, |ui| {
            ui.row().w_fill().min_h(size::HIT).gap(space::MEDIUM).items_center().children(|ui| {
                ui.text(step).mono().text_sm().w_fill().selectable();
                let copy = ui.button("Copy the command").icon(IconName::Copy).outline();
                if copy.aria_label(format_args!("Copy {step}")).clicked() {
                    event = Some(step.clone());
                }
            });
        });
    }
    event
}
