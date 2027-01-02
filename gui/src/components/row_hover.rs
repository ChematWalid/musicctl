//! The row of a table under the pointer, for what is shown only there.

use cpui::{Response, TableResponse, Ui};

/// It is known only after the table: this is the last frame's.
#[derive(Clone, Copy, Default)]
pub struct RowHover {
    row: Option<usize>,
    on_button: Option<usize>,
}

impl RowHover {
    /// For the table that is drawn next at this place.
    pub fn new(ui: &mut Ui<'_>) -> RowHover {
        RowHover { row: ui.local("hovered", || None), on_button: None }
    }

    pub fn is_on(&self, row: usize) -> bool {
        self.row == Some(row)
    }

    /// Notes a button that `row` shows. The row is not hovered while its button is: without this the
    /// button would go away under the pointer.
    pub fn note_button(&mut self, row: usize, button: &Response) {
        self.note(row, button.hovered());
    }

    /// The same for one that is `hovered` or not.
    pub fn note(&mut self, row: usize, hovered: bool) {
        self.on_button = hovered.then_some(row).or(self.on_button);
    }

    /// The row under the pointer in this frame, also where its buttons are.
    pub fn now(&self, table: &TableResponse) -> Option<usize> {
        self.on_button.or(table.hovered())
    }

    /// Notes the row under the pointer for the next frame.
    pub fn keep(&self, ui: &mut Ui<'_>, table: &TableResponse) {
        let hovered = self.now(table);
        if hovered != self.row {
            ui.local_mut("hovered", || None, |kept| *kept = hovered);
            ui.request_repaint();
        }
    }
}
