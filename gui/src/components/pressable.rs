//! Any content that works like a button or a link.

use cpui::accesskit::Role;
use cpui::{Key, Rect, Response, Sizing, Ui};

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
    let radius = ui.theme().radius;
    let pressed = ui.stack().w_fill().h(height).children(|ui| {
        let area = ui.canvas(Sizing::FILL, height).keys(&[Key::Enter, Key::Space]).rounded(radius);
        let area = area.aria_role(role).aria_label(name);
        let area = if let Some(why) = chosen { area.aria_description(why) } else { area };
        let area = area.paint(|p| {
            let state = p.response();
            let t = *p.theme();
            let light = match (chosen.is_some(), state.pressed(), state.hovered()) {
                (true, ..) | (_, true, _) => 1.0,
                (_, _, true) => 0.6,
                _ => return,
            };
            let (w, h) = p.size();
            p.rounded(Rect::new(0.0, 0.0, w, h), radius, t.muted.alpha(t.muted.a * light));
        });
        content(ui);
        area
    });
    (activated(ui, &pressed), pressed)
}

fn activated(ui: &Ui<'_>, area: &Response) -> bool {
    area.clicked() || [Key::Enter, Key::Space].iter().any(|&key| ui.key_pressed_on(area, key))
}
