//! What is on the pointer, and files that are dropped on the window.

use std::path::PathBuf;
use std::time::Duration;

use cpui::{CursorIcon, Key, Place, Rect, Shortcut, Ui};

use super::Gui;
use crate::components::cover::cover;
use crate::components::sidebar::SidebarForm;
use crate::nav::Page;
use crate::state::covers::Art;
use crate::state::dragging::{Deed, Offer, Says};
use crate::theme::{motion, size, space};

/// What opens when songs are held over it.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Door {
    /// The narrow sidebar.
    Rail,
    /// The page with all playlists.
    Playlists,
}

/// What the songs are held over.
#[derive(Default)]
pub struct Hold {
    /// Of this frame.
    pub over: Option<Door>,
    /// Since when.
    since: Option<(Door, Duration)>,
    /// The narrow sidebar is wide until they are dropped.
    pub peek: bool,
}

impl Gui {
    /// Notes the keys that are held, and ends what was dragged after Escape, or when nobody saw the button go up.
    pub(super) fn begin_dragging(&mut self, ui: &mut Ui<'_>) {
        if self.shared.dragged.is_none() {
            self.hold = Hold::default();
            return;
        }
        let input = ui.input();
        let escape =
            input.keys.contains(&Key::Escape) || input.shortcuts.contains(&Shortcut::new(Key::Escape));
        let ends = escape || !(input.down || input.released);
        let held = (input.shift, input.command);
        if ends {
            ui.take_key(Key::Escape);
            self.shared.dragged = None;
        } else if let Some(dragged) = &mut self.shared.dragged {
            (dragged.moves, dragged.asks) = held;
        }
    }

    /// Shows what is dragged at the pointer, and what it is over. After everything else is drawn.
    pub(super) fn end_dragging(&mut self, ui: &mut Ui<'_>) {
        self.open_door(ui);
        let shared = &mut self.model.shared;
        let Some(dragged) = &shared.dragged else { return };
        let over = dragged.take_over();
        if ui.input().released {
            shared.dragged = None;
            ui.request_repaint();
            return;
        }
        ui.set_cursor(match &over {
            Some((
                _,
                Ok(Offer {
                    deed: Deed::Reorder(_) | Deed::MoveInto(_) | Deed::Ask { moves: true, .. }, ..
                }),
            )) => CursorIcon::Move,
            Some((_, Ok(_))) => CursorIcon::Copy,
            Some((_, Err(_))) => CursorIcon::NotAllowed,
            None => CursorIcon::Grabbing,
        });
        if let Some((Some(area), says)) = &over {
            light_up(ui, *area, says);
        }
        let first = dragged.picked.as_ref().and_then(|picked| picked.songs.first());
        let file = first.map(|song| song.file.clone()).unwrap_or_default();
        let art = shared.covers.track(ui, &file, size::COVER_ROW);
        label(ui, (&art, &file), &dragged.name, over.map(|(_, says)| says));
    }

    /// Opens what the songs were held over for a moment.
    fn open_door(&mut self, ui: &mut Ui<'_>) {
        let hold = &mut self.hold;
        let over = hold.over.take().filter(|_| self.model.shared.dragged.is_some());
        let now = ui.elapsed();
        hold.since = over.map(|door| match hold.since {
            Some((before, since)) if before == door => (door, since),
            _ => (door, now),
        });
        let Some((door, since)) = hold.since else { return };
        let left = Duration::from_secs_f32(motion::HOLD).saturating_sub(now.saturating_sub(since));
        if !left.is_zero() {
            ui.request_repaint_after(left);
            return;
        }
        hold.since = None;
        match door {
            Door::Rail => hold.peek = true,
            Door::Playlists => self.model.page = Page::Playlists,
        }
        ui.request_repaint();
    }

    /// Notes that songs are over the narrow sidebar, which is `form` now.
    pub(super) fn hold_over_rail(&mut self, ui: &Ui<'_>, form: SidebarForm) {
        let on_it = ui.input().pointer.is_some_and(|(x, _)| x < size::RAIL);
        if form == SidebarForm::Rail && on_it && self.shared.dragged.is_some() {
            self.hold.over = Some(Door::Rail);
        }
    }

    /// Takes files from the file manager.
    pub(super) fn take_files(&mut self, ui: &mut Ui<'_>) {
        let files: Vec<PathBuf> = ui.dropped_files().to_vec();
        if !files.is_empty() {
            self.model.add_files(ui, files);
        }
        if ui.files_hovering() {
            let t = ui.theme();
            let around = ui.overlay(Place::Center).p(space::LARGE).rounded(t.radius).bg_surface();
            around.border(2, t.accent).children(|ui| {
                ui.text("Drop songs to copy them into your library, or playlists and themes to import them");
            });
        }
    }
}

/// Marks what the songs are over.
fn light_up(ui: &mut Ui<'_>, area: Rect, says: &Says) {
    let t = ui.theme();
    let light = ui.overlay(Place::At(area.x, area.y)).w(area.w).h(area.h).rounded(t.radius);
    let light = match says {
        Ok(_) => light.border(2, t.accent).bg(t.accent.alpha(0.14)),
        Err(_) => light.border(1, t.border_strong).bg(t.background.alpha(0.6)),
    };
    light.children(|_| {});
}

/// What is dragged, beside the pointer: a cover, its file, the `name`, and what happens here.
fn label(ui: &mut Ui<'_>, (art, file): (&Art, &str), name: &str, says: Option<Says>) {
    let Some((x, y)) = ui.input().pointer else { return };
    let t = ui.theme();
    let beside = Place::At(x + space::MEDIUM, y + space::MEDIUM);
    let label = ui.overlay(beside).p(space::SMALL).rounded(t.radius).bg_surface().border(1, t.border);
    label.shadow(size::MENU_SHADOW, space::TIGHT, t.shadow).children(|ui| {
        ui.row().gap(space::SMALL).items_center().children(|ui| {
            cover(ui, art, file, size::COVER_ROW);
            ui.column().max_w(size::DRAG_LABEL).children(|ui| {
                ui.text(name).truncate().font_medium();
                let (text, hint) = match says {
                    Some(Ok(Offer { says, hint, .. })) => (says, hint),
                    Some(Err(why)) => (why, None),
                    None => return,
                };
                ui.text(text).muted().text_sm().truncate();
                if let Some(hint) = hint {
                    ui.text(hint).muted().text_sm();
                }
            });
        });
    });
}
