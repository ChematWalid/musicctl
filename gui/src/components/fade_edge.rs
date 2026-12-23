//! A soft edge that says that there is more to scroll to.

use cpui::{Color, Gradient, Ui};

use crate::theme::space;

/// Lets what is at the bottom of the stack around it fade into `background`. Leave [`space::WIDE`]
/// free at the end of what scrolls, so that its last line can come out of it.
pub fn fade_edge(ui: &mut Ui<'_>, background: Color) {
    let up = Gradient::linear(0.0, background, background.alpha(0.0));
    ui.column().absolute().bottom(0).left(0).right(0).h(space::WIDE).bg_gradient(up).children(|_| {});
}
