//! Any content that works like a button or a link.

use cpui::accesskit::Role;
use cpui::{Key, Response, Sizing, Ui};

/// Enter uses it, and Space unless it is a link; what the others do is up to who draws it.
const KEYS: [Key; 4] = [Key::Enter, Key::Left, Key::Right, Key::Space];

/// What is known of it before it is drawn.
pub struct Pressable<'a> {
    pub role: Role,
    /// What it is called.
    pub name: &'a str,
    /// What else a screen reader says; may be empty.
    pub about: &'a str,
    pub height: f32,
    /// It is the one of several that is open or in use.
    pub chosen: bool,
}

/// What happened to it.
#[derive(Clone, Copy)]
pub struct Pressed {
    /// It was clicked, or used with the keyboard.
    pub used: bool,
    /// All of it, for tooltips and menus.
    pub whole: Response,
    /// The part that takes the keyboard.
    pub keys: Response,
}

impl Pressable<'_> {
    /// Draws `content` over an area that can be clicked and focused, and that lights up under the pointer.
    pub fn show(&self, ui: &mut Ui<'_>, content: impl FnOnce(&mut Ui<'_>)) -> Pressed {
        let used_by = if self.role == Role::Link { &KEYS[..3] } else { &KEYS[..] };
        let t = ui.theme();
        let around = ui.stack().w_fill().h(self.height).rounded(t.radius);
        let around = if self.chosen {
            around.bg(t.muted)
        } else {
            let light = t.muted.alpha(t.muted.a * 0.6);
            around.hover(move |style| style.bg(light)).active(move |style| style.bg(t.muted))
        };
        // The pointer belongs to what is around: a press on a picture in it never reaches the area below.
        let (keys, whole) = around.children_with_response(|ui| {
            let area = ui.canvas(Sizing::FILL, self.height).keys(used_by).rounded(t.radius);
            let area = area.aria_role(self.role).aria_label(self.name);
            let area = if self.about.is_empty() { area } else { area.aria_description(self.about) };
            let area = area.pointer_events_none().paint(|_| {});
            content(ui);
            area
        });
        if whole.pressed() {
            ui.focus(&keys);
        }
        let by_keys = [Key::Enter, Key::Space]
            .iter()
            .any(|key| used_by.contains(key) && ui.key_pressed_on(&keys, *key));
        // Only a screen reader clicks the area.
        Pressed { used: whole.clicked() || keys.clicked() || by_keys, whole, keys }
    }
}
