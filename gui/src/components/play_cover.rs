//! A cover that plays what it stands for, or opens its page.

use cpui::{IconName, Response, Theme, Ui};

use super::cover::cover_with;
use super::own_keys::pass_press;
use crate::state::covers::Art;
use crate::theme::{COVER_SCRIM, ON_SCRIM, cover_radius};

/// What a click on a cover does.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CoverUse {
    Play,
    Open,
}

/// The cover of `name`, `side` wide, with a play button on it that shows under the pointer and with the
/// keyboard. `of` names it for [`cover_with`]. Tab stops at it if `tab_stop`. Returns the button.
pub fn play_cover(ui: &mut Ui<'_>, art: &Art, of: &str, side: f32, name: &str, tab_stop: bool) -> Response {
    cover_button(ui, (art, of, side), CoverUse::Play, &format!("Play {name}"), tab_stop)
}

/// The same for any use. `label` says what a click does.
pub fn cover_button(
    ui: &mut Ui<'_>,
    (art, of, side): (&Art, &str, f32),
    does: CoverUse,
    label: &str,
    tab_stop: bool,
) -> Response {
    let icon = match does {
        CoverUse::Play => IconName::Play,
        CoverUse::Open => IconName::ChevronRight,
    };
    let mut shown_button = None;
    cover_with(ui, art, of, side, "", |ui| {
        let shown = ui.local("shown", || false);
        let (veil, ink) =
            if shown { (COVER_SCRIM, ON_SCRIM) } else { (COVER_SCRIM.alpha(0.0), ON_SCRIM.alpha(0.0)) };
        let over = Theme {
            muted: COVER_SCRIM,
            foreground: ink,
            control_height: side,
            radius: cover_radius(side),
            ..ui.theme()
        };
        let button = ui.column().size(side, side).bg(veil).children(|ui| {
            ui.with_theme(over, |ui| {
                let button = ui.button(label).icon(icon).icon_only();
                button.ghost().tab_stop(tab_stop).tooltip(label).response()
            })
        });
        pass_press(ui, &button);
        shown_button = Some(button);
        let now = button.hovered() || button.focused();
        if now != shown {
            ui.local_mut("shown", || false, |kept| *kept = now);
            ui.request_repaint();
        }
    });
    shown_button.expect("a cover draws what is on it")
}

#[cfg(test)]
mod tests {
    use cpui::{App, Key};
    use cpui_test::Harness;

    use super::*;

    struct Page {
        art: Art,
    }

    impl App for Page {
        fn ui(&mut self, ui: &mut Ui<'_>) {
            play_cover(ui, &self.art, "a.mp3", 40.0, "A", true);
        }
    }

    #[test]
    fn the_button_stays_the_same_when_the_cover_arrives() {
        let mut harness = Harness::new(Page { art: Art::Waiting });
        harness.key(Key::Tab);
        assert_eq!(harness.focused().and_then(|it| it.name().map(str::to_owned)).as_deref(), Some("Play A"));
        harness.app.art = Art::None;
        harness.settle();
        assert_eq!(harness.focused().and_then(|it| it.name().map(str::to_owned)).as_deref(), Some("Play A"));
    }
}
