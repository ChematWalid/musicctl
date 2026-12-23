//! A table that looks like a list.

use cpui::{Theme, Ui};

use crate::theme::space;

/// Draws a table whose covers make the rows: without a frame and lines, as CPUI has no option
/// for that, its covers in line with what is above it, and the upper `cut` of its header, which is as
/// high as a row, above what is visible.
pub fn bare<R>(ui: &mut Ui<'_>, cut: f32, table: impl FnOnce(&mut Ui<'_>) -> R) -> R {
    let t = ui.theme();
    let plain = Theme { border: t.border.alpha(0.0), ..t };
    let out = -space::MEDIUM;
    ui.stack().fill().children(|ui| {
        let window = ui.stack().absolute().top(0).bottom(0).left(out).right(out).overflow_hidden();
        window.children(|ui| {
            let all = ui.column().absolute().top(-cut).bottom(0).left(0).right(0);
            all.children(|ui| ui.with_theme(plain, table))
        })
    })
}
