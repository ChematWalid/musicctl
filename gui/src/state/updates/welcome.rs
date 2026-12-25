//! The first start of a new version: what is new in it.

use cpui::Ui;

use super::{Look, Mode, RELEASE, Release};
use crate::nav::{Command, Page};
use crate::state::model::Model;
use crate::state::news::{VERSION, tell_in_short};

/// How far musicctl is with finding the notes of this version.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Welcome {
    /// What it remembers was not asked for.
    Begins,
    Remembers,
    /// GitHub was asked too.
    Asked,
}

impl Model {
    /// For the first time that the GUI is drawn.
    pub fn welcome(&mut self) {
        if self.window.updated {
            self.updates.welcome = Some(Welcome::Begins);
        } else {
            VERSION.clone_into(&mut self.window.state.version);
        }
    }

    /// Shows what is new once, when nothing else is in front. Without notes a message has it in one line.
    pub(super) fn follow_welcome(&mut self, ui: &mut Ui<'_>) {
        let Some(so_far) = self.updates.welcome.filter(|_| !self.updates.now.loading) else { return };
        let value = self.updates.now.value.as_ref();
        let may_ask = value.is_some_and(|update| !update.looked && update.mode != Mode::Off);
        if self.updates.release().is_none() && so_far == Welcome::Begins {
            self.updates.welcome = Some(Welcome::Remembers);
            self.look_for_update(ui, Look::WhenDue);
        } else if self.updates.release().is_none() && so_far == Welcome::Remembers && may_ask {
            self.updates.welcome = Some(Welcome::Asked);
            self.look_for_update(ui, Look::ForNotes);
        } else if !self.shared.questions.in_front && self.page != Page::Setup {
            self.greet(ui);
        }
    }

    fn greet(&mut self, ui: &mut Ui<'_>) {
        (self.updates.welcome, self.window.updated) = (None, false);
        VERSION.clone_into(&mut self.window.state.version);
        if self.updates.release().is_some() {
            self.updates.is_first_start = true;
            ui.open_dialog(RELEASE);
        } else {
            tell_in_short(ui);
        }
    }

    /// Shows what is new in this version; its page, when musicctl does not know it.
    pub fn show_release(&mut self, ui: &mut Ui<'_>) {
        if self.updates.release().is_some() {
            self.updates.is_first_start = false;
            ui.open_dialog(RELEASE);
        } else {
            ui.trigger(Command::News);
        }
    }
}

impl super::Updates {
    /// What musicctl knows of the version that runs.
    pub fn release(&self) -> Option<Release<'_>> {
        let update = self.now.value.as_ref()?;
        let known = [
            (&update.newest, &update.published, &update.notes),
            (&update.installed, &update.installed_published, &update.installed_notes),
        ];
        let own =
            known.into_iter().find(|(version, _, notes)| *version == VERSION && !notes.trim().is_empty());
        own.map(|(version, published, notes)| Release { version, published, notes })
    }
}
