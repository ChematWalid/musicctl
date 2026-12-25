//! The colour that the window takes from the cover that plays.

use std::time::Duration;

use cpui::Ui;

use super::Gui;
use crate::state::model::Model;
use crate::theme::{self, Tint, is_lively, motion};

/// A change of colour over some time.
#[derive(Default)]
pub struct Fade {
    from: Tint,
    to: Tint,
    /// When it started; `None` when it is over.
    since: Option<Duration>,
}

impl Fade {
    /// Goes to `to` from what is shown now. At once when `seconds` is 0.
    fn start(&mut self, to: Tint, now: Duration, seconds: f32) {
        if self.to != to {
            self.from = self.at(now, seconds);
            self.to = to;
            self.since = Some(now);
        }
    }

    /// It slows down towards the end.
    fn at(&self, now: Duration, seconds: f32) -> Tint {
        let Some(since) = self.since.filter(|_| seconds > 0.0) else { return self.to };
        let t = now.saturating_sub(since).as_secs_f32() / seconds;
        if t >= 1.0 { self.to } else { self.from.mix(self.to, 1.0 - (1.0 - t).powi(3)) }
    }
}

impl Gui {
    /// Moves the accent towards that of the cover that plays.
    ///
    /// The old colour stays until the new cover is read. Another colour is no reason to move again where
    /// nothing should.
    pub(super) fn take_colour(&mut self, ui: &mut Ui<'_>) {
        let Model { player, shared, .. } = &mut self.model;
        let now = &player.now;
        let palette = match now.file.as_deref().filter(|_| now.has_song()) {
            Some(file) => shared.covers.palette(file),
            None => Some(None),
        };
        let time = ui.elapsed();
        let seconds = if is_lively(&ui.theme()) { motion::TINT } else { 0.0 };
        if let Some(palette) = palette {
            self.tint.start(palette.map(Tint::from).unwrap_or_default(), time, seconds);
        }
        let tint = self.tint.at(time, seconds);
        if self.tint.since.is_some() {
            if tint == self.tint.to {
                self.tint.since = None;
            }
            ui.request_repaint();
        }
        self.wear(ui, tint);
    }

    /// Puts on what the GUI is to wear, if that is something else than before.
    fn wear(&mut self, ui: &mut Ui<'_>, tint: Tint) {
        let look = &self.model.shared.look;
        if self.worn.0 != *look || self.worn.1 != tint {
            let [light, dark] = theme::themes(look, tint, self.still);
            ui.set_themes(light, dark);
            if self.worn.0.brightness != look.brightness {
                ui.set_appearance(look.brightness.appearance());
            }
            self.worn = (look.clone(), tint);
            ui.request_repaint();
        }
    }

    /// The colour that is shown in this frame.
    pub(super) fn tint(&self, ui: &Ui<'_>) -> Tint {
        self.tint.at(ui.elapsed(), motion::TINT)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::colour::{Lab, Palette};

    #[test]
    fn a_change_starts_from_what_is_shown() {
        let tint = |hue| {
            let accent = Lab::lch(0.6, 0.15, hue);
            Tint::from(Palette { accent: Some(accent), tone: accent })
        };
        let at = |ms| Duration::from_millis(ms);
        let mut fade = Fade::default();
        fade.start(tint(1.0), at(0), 1.0);
        assert_eq!(fade.at(at(0), 1.0), Tint::default());
        let middle = fade.at(at(500), 1.0);
        assert!(middle != Tint::default() && middle != tint(1.0));
        fade.start(tint(2.0), at(500), 1.0);
        assert_eq!(fade.at(at(500), 1.0), middle, "no jump");
        assert_eq!(fade.at(at(1500), 1.0), tint(2.0));
        fade.start(tint(1.0), at(2000), 0.0);
        assert_eq!(fade.at(at(2000), 0.0), tint(1.0), "without motion");
    }
}
