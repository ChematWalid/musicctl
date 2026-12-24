//! A soft edge that says that there is more to scroll to.

use cpui::{Color, Gradient, Ui};

#[derive(Clone, Copy)]
pub enum Edge {
    Top,
    Bottom,
}

/// Lets what is at the `edge` of the stack around it fade into `background`, `height` high. Leave as much
/// free at the end of what scrolls, so that its last line can come out of it.
pub fn fade_edge(ui: &mut Ui<'_>, edge: Edge, height: f32, background: Color) {
    let strip = ui.column().absolute().left(0).right(0).h(height);
    let (strip, angle) = match edge {
        Edge::Top => (strip.top(0), 180.0),
        Edge::Bottom => (strip.bottom(0), 0.0),
    };
    strip.bg_gradient(Gradient::linear(angle, background, background.alpha(0.0))).children(|_| {});
}
