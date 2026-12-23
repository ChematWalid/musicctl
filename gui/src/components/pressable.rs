//! Any content that works like a button or a link.

use cpui::accesskit::Role;
use cpui::{Key, Response, Sizing, Ui};

/// Draws `content`, `height` tall, over an area that can be clicked and focused, and that lights
/// up under the pointer. `name` is what it is called; `chosen` marks one of several and says why. Returns
/// whether it was used, and the area, e.g. for a tooltip.
pub fn pressable(
    ui: &mut Ui<'_>,
    (role, name): (Role, &str),
    height: f32,
    chosen: Option<&str>,
    content: impl FnOnce(&mut Ui<'_>),
) -> (bool, Response) {
    let t = ui.theme();
    let around = ui.stack().w_fill().h(height).rounded(t.radius);
    let around = if chosen.is_some() {
        around.bg(t.muted)
    } else {
        let light = t.muted.alpha(t.muted.a * 0.6);
        around.hover(move |style| style.bg(light)).active(move |style| style.bg(t.muted))
    };
    // A press on a picture in it goes to what is around the picture, not to the area below.
    let (area, around) = around.children_with_response(|ui| {
        let area = ui.canvas(Sizing::FILL, height).keys(&[Key::Enter, Key::Space]).rounded(t.radius);
        let area = area.aria_role(role).aria_label(name);
        let area = if let Some(why) = chosen { area.aria_description(why) } else { area };
        let area = area.paint(|_| {});
        content(ui);
        area
    });
    (around.clicked() || activated(ui, &area), around)
}

fn activated(ui: &Ui<'_>, area: &Response) -> bool {
    area.clicked() || [Key::Enter, Key::Space].iter().any(|&key| ui.key_pressed_on(area, key))
}
