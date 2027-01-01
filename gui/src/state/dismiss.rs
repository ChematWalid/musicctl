//! What a control opens, and closes when it is used again: panels, dialogs, and views in front of a page.
//!
//! Pages of the sidebar, tabs and filters are chosen, not opened: they stay when they are chosen again.

use cpui::Ui;

use super::model::Model;
use super::tabs::Beside;
use crate::nav::Page;

pub trait Dismissible {
    fn is_open(&self, ui: &Ui<'_>) -> bool;
    fn open(&mut self, ui: &mut Ui<'_>);
    fn close(&mut self, ui: &mut Ui<'_>);

    /// For the control that opens it.
    fn activate(&mut self, ui: &mut Ui<'_>) {
        if self.is_open(ui) {
            self.close(ui);
        } else {
            self.open(ui);
        }
    }
}

/// A panel in the page, which notes whether it is open.
impl Dismissible for bool {
    fn is_open(&self, _: &Ui<'_>) -> bool {
        *self
    }

    fn open(&mut self, _: &mut Ui<'_>) {
        *self = true;
    }

    fn close(&mut self, _: &mut Ui<'_>) {
        *self = false;
    }
}

/// The dialog of this name.
pub struct Dialog(pub &'static str);

impl Dismissible for Dialog {
    fn is_open(&self, ui: &Ui<'_>) -> bool {
        ui.is_dialog_open(self.0)
    }

    fn open(&mut self, ui: &mut Ui<'_>) {
        let Dialog(name) = *self;
        ui.open_dialog(name);
    }

    fn close(&mut self, ui: &mut Ui<'_>) {
        ui.close_dialog(self.0);
    }
}

/// What plays, with this beside its cover. It is in front of the place that it was opened from, which may be itself
/// with something else beside the cover.
pub struct PlayingView<'a> {
    pub model: &'a mut Model,
    pub beside: Beside,
}

impl Dismissible for PlayingView<'_> {
    fn is_open(&self, _: &Ui<'_>) -> bool {
        self.model.page == Page::Playing && self.model.shared.here.tabs.beside == self.beside
    }

    fn open(&mut self, _: &mut Ui<'_>) {
        self.model.trail.step();
        self.model.page = Page::Playing;
        self.model.shared.here.tabs.beside = self.beside;
    }

    fn close(&mut self, ui: &mut Ui<'_>) {
        self.model.back(ui);
    }
}
