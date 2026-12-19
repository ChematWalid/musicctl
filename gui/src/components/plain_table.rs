//! Tables that only show something.

use cpui::{TableColumn, Ui};

/// A table that only shows `rows`, as tall as they are.
pub fn plain_table(ui: &mut Ui<'_>, columns: &[TableColumn<'_>], rows: &[Vec<String>]) {
    ui.table(columns, rows.len()).show(|row, i| {
        for cell in &rows[i] {
            row.text(cell).truncate();
        }
    });
}
