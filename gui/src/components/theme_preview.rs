//! A small picture of the GUI in a theme: the sidebar, songs, a button and the player bar.

use cpui::{Font, Painter, Rect, Sizing, Theme, Ui};

use crate::theme::{SELECTED, cover_radius, size, text};

/// The picture is this many parts high; everything in it is measured in them.
const PARTS: f32 = 24.0;
/// How wide the sidebar is, and how high the player bar.
const SIDEBAR: f32 = 12.0;
const PLAYER: f32 = 5.0;

/// Draws `theme`, whose sidebar is `shelf`, whatever theme is on.
pub fn theme_preview(ui: &mut Ui<'_>, theme: Theme, shelf: cpui::Color) {
    ui.canvas(Sizing::FILL, size::THEME_PREVIEW).pointer_events_none().paint(move |p| {
        let (w, h) = p.size();
        let part = h / PARTS;
        let page = Rect::new(SIDEBAR * part, 0.0, w - SIDEBAR * part, h - PLAYER * part);
        p.rect(Rect::new(0.0, 0.0, w, h), shelf);
        p.rect(page, theme.background);
        p.line((page.x, 0.0), (page.x, page.h), 1.0, theme.border);
        p.line((0.0, page.h), (w, page.h), 1.0, theme.border);
        sidebar(p, &theme, part);
        songs(p, &theme, page, part);
        player(p, &theme, Rect::new(0.0, page.h, w, PLAYER * part), part);
    });
}

/// A line that stands for words.
fn words(p: &mut Painter<'_>, (x, y): (f32, f32), width: f32, part: f32, colour: cpui::Color) {
    p.rounded(Rect::new(x, y, width, part), part / 2.0, colour);
}

fn sidebar(p: &mut Painter<'_>, theme: &Theme, part: f32) {
    let light = Rect::new(part, 1.5 * part, (SIDEBAR - 2.0) * part, 3.0 * part);
    p.rounded(light, theme.radius_sm, theme.muted);
    for (line, width) in [7.0, 6.0, 7.5, 5.0].into_iter().enumerate() {
        let colour = if line == 0 { theme.foreground } else { theme.muted_foreground };
        words(p, (2.0 * part, (2.5 + 3.5 * line as f32) * part), width * part, part, colour);
    }
}

/// A title with the button, and two songs, the second of which is selected.
fn songs(p: &mut Painter<'_>, theme: &Theme, page: Rect, part: f32) {
    let left = page.x + 2.0 * part;
    let font = Font::ui(text::PREVIEW).bold();
    p.text(font, (left, 1.5 * part), "Aa", theme.foreground);
    let button = Rect::new(page.right() - 11.0 * part, 1.5 * part, 9.0 * part, 3.5 * part);
    p.rounded(button, theme.radius.min(button.h / 2.0), theme.accent);
    words(p, (button.x + 2.0 * part, button.y + 1.25 * part), 5.0 * part, part, theme.accent_foreground);
    for line in 0..2 {
        let row = Rect::new(page.x + part, (6.5 + 6.0 * line as f32) * part, page.w - 2.0 * part, 5.5 * part);
        if line == 1 {
            p.rounded(row, theme.radius, theme.background.mix(theme.accent, SELECTED));
        }
        let cover = Rect::new(left, row.y + 0.75 * part, 4.0 * part, 4.0 * part);
        p.rounded(cover, cover_radius(cover.w), theme.border_strong);
        let beside = cover.right() + 1.5 * part;
        words(p, (beside, cover.y + 0.5 * part), 13.0 * part, part, theme.foreground);
        words(p, (beside, cover.y + 2.5 * part), 8.0 * part, part, theme.muted_foreground);
    }
}

fn player(p: &mut Painter<'_>, theme: &Theme, bar: Rect, part: f32) {
    let middle = bar.y + bar.h / 2.0;
    words(p, (2.0 * part, middle - part / 2.0), 6.0 * part, part, theme.foreground);
    let (from, to) = (SIDEBAR * part, bar.w - 2.0 * part);
    p.line((from, middle), (to, middle), part / 2.0, theme.border_strong);
    let now = from + (to - from) * 0.4;
    p.line((from, middle), (now, middle), part / 2.0, theme.accent);
    p.rounded(Rect::new(now - part, middle - part, 2.0 * part, 2.0 * part), part, theme.accent);
}
