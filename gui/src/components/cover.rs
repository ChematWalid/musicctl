//! Covers of tracks, and what stands for those that have none.

use std::hash::{DefaultHasher, Hash, Hasher};

use cpui::{Container, Rect, Ui};

use crate::state::covers::Art;
use crate::theme::{self, cover_radius};

/// A cover, `side` pixels wide and high, also while it is read. `of` names the track, which gives
/// a sleeve of its own to one without a cover.
pub fn cover(ui: &mut Ui<'_>, art: &Art, of: &str, side: f32) {
    cover_with(ui, art, of, side, "", |_| {});
}

/// The same with `alt`, what a screen reader says of it (empty: nothing, the name is beside it),
/// and `over` drawn on it.
///
/// The button is known by a name: what is before it is another when the picture arrives, and it must stay the
/// same.
pub fn cover_with(
    ui: &mut Ui<'_>,
    art: &Art,
    of: &str,
    side: f32,
    alt: &str,
    over: impl FnOnce(&mut Ui<'_>),
) {
    let t = ui.theme();
    frame(ui, side).children(|ui| {
        match art {
            Art::Waiting => ui.column().size(side, side).bg(t.muted).children(|_| {}),
            Art::None => sleeve(ui, of, side, alt),
            Art::Picture(bitmap) => {
                ui.image(bitmap).size(side, side).when(!alt.is_empty(), |image| image.alt(alt));
            }
        }
        edge(ui, side);
        ui.key("over", over);
    });
}

/// Covers that stand for a playlist: four in a square, else the first.
pub fn mosaic(ui: &mut Ui<'_>, art: Option<&[Art]>, of: &str, side: f32) {
    match art {
        None => cover(ui, &Art::Waiting, of, side),
        Some(art @ [_, _, _, _]) => {
            let half = side / 2.0;
            frame(ui, side).children(|ui| {
                ui.grid_cols(2).size(side, side).children(|ui| {
                    for art in art {
                        match art {
                            Art::Picture(bitmap) => drop(ui.image(bitmap).size(half, half)),
                            _ => {
                                let muted = ui.theme().muted;
                                ui.column().size(half, half).bg(muted).children(|_| {});
                            }
                        }
                    }
                });
                edge(ui, side);
            });
        }
        Some(art) => cover(ui, art.first().unwrap_or(&Art::None), of, side),
    }
}

fn frame<'u, 'a>(ui: &'u mut Ui<'a>, side: f32) -> Container<'u, 'a> {
    ui.stack().size(side, side).rounded(cover_radius(side)).overflow_hidden()
}

/// A hairline inside the edge.
fn edge(ui: &mut Ui<'_>, side: f32) {
    let color = theme::cover_edge(&ui.theme());
    ui.column().size(side, side).rounded(cover_radius(side)).border(1, color).children(|_| {});
}

/// A plain sleeve with the grooves of its record showing from a corner. The corner and the colour
/// are always the same for the same track.
fn sleeve(ui: &mut Ui<'_>, of: &str, side: f32, alt: &str) {
    let mut hasher = DefaultHasher::new();
    of.hash(&mut hasher);
    let hash = hasher.finish();
    let hue = (hash % 12) as f32 / 12.0 * std::f32::consts::TAU;
    let (paper, ink) = theme::sleeve(&ui.theme(), hue);
    let corner = (side * (hash >> 8 & 1) as f32, side * (hash >> 9 & 1) as f32);
    let canvas = ui.canvas(side, side).pointer_events_none();
    let canvas = if alt.is_empty() {
        canvas
    } else {
        canvas.aria_role(cpui::accesskit::Role::Image).aria_label(format_args!("{alt} (none)"))
    };
    canvas.paint(|p| {
        p.rect(Rect::new(0.0, 0.0, side, side), paper);
        let disc = |r: f32| Rect::new(corner.0 - r, corner.1 - r, 2.0 * r, 2.0 * r);
        p.rounded(disc(side * 0.78), side * 0.78, ink);
        let line = (side / 60.0).max(1.0);
        let grooves = if side < 80.0 { 2 } else { 6 };
        for i in 0..grooves {
            let radius = side * (0.42 + 0.36 * (i as f32 + 0.5) / grooves as f32);
            p.circle(corner, radius, line, paper.alpha(0.55));
        }
        p.rounded(disc(side * 0.3), side * 0.3, paper);
        p.rounded(disc(side * 0.06), side * 0.06, ink);
    });
}
