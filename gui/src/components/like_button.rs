//! The heart of a song: outlined, or filled when it is liked.

use cpui::{FillRule, IconName, Motion, Path, Theme, Ui};

use super::own_keys::pass_press;
use crate::state::library::Source;
use crate::theme::{motion, size};

/// What was asked of a song by its names and its heart.
#[derive(Clone, Debug, PartialEq)]
pub enum SongEvent {
    /// The page of an artist or album.
    Open(Source),
    /// To like it, or no longer.
    Like(bool),
}

/// What a click does, in words.
pub fn like_name(liked: bool) -> &'static str {
    if liked { "Remove from Liked" } else { "Like" }
}

pub struct LikeButton<'a> {
    pub liked: bool,
    /// The song is not in the library: a click downloads it too.
    pub adds: bool,
    /// The key that does the same.
    pub key: Option<&'static str>,
    /// Whether Tab stops here; not where a menu does the same.
    pub tab_stop: bool,
    /// The song, where there are several beside each other; else empty.
    pub of: &'a str,
}

impl LikeButton<'_> {
    /// For the song that plays.
    pub fn playing(liked: bool, adds: bool) -> LikeButton<'static> {
        LikeButton { liked, adds, key: Some("L"), tab_stop: true, of: "" }
    }

    /// Returns whether it was used.
    ///
    /// Filled or not tells the state; a filled button around it would say it twice.
    pub fn show(&self, ui: &mut Ui<'_>) -> bool {
        let name = if self.adds { "Add and like" } else { like_name(self.liked) };
        let whole = if self.of.is_empty() { name.to_owned() } else { format!("{name}: {}", self.of) };
        let tip = self.key.map_or(name.to_owned(), |key| format!("{name} ({key})"));
        let t = ui.theme();
        let quiet = Theme { secondary: t.muted.alpha(0.0), ..t };
        let over = if self.liked { Theme { foreground: t.accent, ..quiet } } else { quiet };
        let grown = ui.animate_with("grown", f32::from(self.liked), Motion::new(motion::LIKE));
        let side = t.control_height_lg.max(size::HIT);
        ui.stack().size(side, side).children(|ui| {
            let mut pressed = self.liked;
            let used = ui.with_theme(over, |ui| {
                let button = ui.toggle(&mut pressed, whole).icon(IconName::Heart).icon_only().large();
                let heart = button.tab_stop(self.tab_stop).tooltip(tip).response();
                pass_press(ui, &heart);
                heart.changed()
            });
            if grown > 0.0 {
                ui.canvas(side, side).pointer_events_none().paint(|p| {
                    p.fill_path(&heart(side / 2.0, size::HEART * grown), FillRule::NonZero, t.accent);
                });
            }
            used
        })
    }
}

/// A heart around (`middle`, `middle`), `side` wide, as large as the outline of the icon.
///
/// Points are in the units of the icon, which is 24 wide.
fn heart(middle: f32, side: f32) -> Path {
    let at = |x: f32, y: f32| (middle + (x - 12.0) * side / 24.0, middle + (y - 12.0) * side / 24.0);
    let curves = [
        [(6.5, 16.6), (2.0, 13.4), (2.0, 9.5)],
        [(2.0, 6.4), (4.4, 4.0), (7.5, 4.0)],
        [(9.3, 4.0), (10.9, 4.7), (12.0, 6.0)],
        [(13.1, 4.7), (14.7, 4.0), (16.5, 4.0)],
        [(19.6, 4.0), (22.0, 6.4), (22.0, 9.5)],
        [(22.0, 13.4), (17.5, 16.6), (12.0, 21.0)],
    ];
    let mut path = Path::default();
    let (x, y) = at(12.0, 21.0);
    path.move_to(x, y);
    for [a, b, to] in curves {
        let [(ax, ay), (bx, by), (x, y)] = [a, b, to].map(|(x, y)| at(x, y));
        path.cubic_to(ax, ay, bx, by, x, y);
    }
    path.close();
    path
}
