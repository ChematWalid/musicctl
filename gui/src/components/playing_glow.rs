//! The light around the cover of what plays.

use std::time::Duration;

use cpui::Ui;

use crate::theme::{cover_radius, glow, is_lively, motion, size};

/// Draws `cover`, `side` wide, with the light around it if it is what is in the player: `playing` tells
/// whether it plays or is paused, and is `None` for anything else.
pub fn playing_glow(ui: &mut Ui<'_>, side: f32, playing: Option<bool>, cover: impl FnOnce(&mut Ui<'_>)) {
    let around = ui.theme();
    let strength = if playing == Some(true) { breath(ui) } else { 1.0 };
    let frame = ui.stack().size(side, side).rounded(cover_radius(side));
    let light = glow(&around);
    let frame = match playing {
        Some(_) => frame.shadow(size::GLOW, 0, light.alpha(light.a * strength)),
        None => frame,
    };
    frame.children(cover);
}

/// How strong the light is now: it breathes slowly, and is still where the desktop or the theme asks for less motion.
fn breath(ui: &mut Ui<'_>) -> f32 {
    if !is_lively(&ui.theme()) {
        return 1.0;
    }
    ui.request_repaint_after(Duration::from_secs_f32(motion::BREATH_STEP));
    let turn = ui.elapsed().as_secs_f32() / motion::BREATH * std::f32::consts::TAU;
    let (low, high) = (motion::BREATH_LOW, 1.0);
    low + (high - low) * (turn.cos() + 1.0) / 2.0
}
