//! The buttons for the window, where the system has none: minimize, maximize and close.

use cpui::{IconName, Theme, Ui};

use crate::theme::size;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum WindowEvent {
    Minimize,
    /// Maximize it, or make it as large as before.
    Maximize(bool),
    Close,
}

/// As Windows has them, in the colours of the theme, and of the same size in every one. Tab passes over them: the keys of the system do the same.
pub fn window_buttons(ui: &mut Ui<'_>) -> Option<WindowEvent> {
    let maximized = ui.window_maximized();
    let (name, icon) = match maximized {
        true => ("Restore", IconName::WindowRestore),
        false => ("Maximize", IconName::WindowMaximize),
    };
    let usual = ui.theme().with_font_size(size::USUAL_TEXT);
    let theme = Theme { control_height: size::WINDOW_BUTTON.1, radius: 0.0, spacing: 0.0, ..usual };
    ui.with_theme(theme, |ui| {
        let buttons = [
            ("Minimize", IconName::Minus, WindowEvent::Minimize),
            (name, icon, WindowEvent::Maximize(!maximized)),
            ("Close", IconName::Close, WindowEvent::Close),
        ];
        buttons.into_iter().fold(None, |used, (name, icon, event)| {
            let clicked = ui.key(icon as u32, |ui| button(ui, name, icon, event));
            used.or(clicked.then_some(event))
        })
    })
}

/// The keyboard does not stay on it: the next Space belongs to the music.
fn button(ui: &mut Ui<'_>, name: &str, icon: IconName, event: WindowEvent) -> bool {
    let lit = event == WindowEvent::Close && ui.local("lit", || false);
    let button = ui.button("").icon(icon).w(size::WINDOW_BUTTON.0).aria_label(name).tab_stop(false);
    let button = if lit { button.danger() } else { button.ghost() };
    let button = button.when(matches!(event, WindowEvent::Maximize(_)), |button| button.maximize_button());
    let button = button.response();
    if button.hovered() != lit && event == WindowEvent::Close {
        ui.local_mut("lit", || false, |kept| *kept = !lit);
        ui.request_repaint();
    }
    if button.clicked() {
        ui.clear_focus();
    }
    button.clicked()
}
