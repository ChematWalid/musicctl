//! Rows and cards that the pointer carries away.

use cpui::{IconName, Theme, Ui};

use crate::theme::size;

/// The row that is dragged from now on: the pointer was pressed on it and then moved. `row` is the one under the
/// pointer. True once for each press.
pub fn drag_started(ui: &mut Ui<'_>, row: Option<usize>) -> Option<usize> {
    let input = ui.input();
    let (pressed, down, pointer) = (input.pressed, input.down && !input.touch, input.pointer);
    ui.local_mut(
        "pressed at",
        || None::<(usize, (f32, f32))>,
        |start| {
            if pressed {
                *start = row.zip(pointer);
            }
            let far =
                |(x, y): (f32, f32), (to_x, to_y): (f32, f32)| (to_x - x).hypot(to_y - y) > size::DRAG_FROM;
            let dragged = start.zip(pointer).filter(|((_, from), to)| down && far(*from, *to));
            if dragged.is_some() || !down {
                *start = None;
            }
            dragged.map(|((row, _), _)| row)
        },
    )
}

/// How a handle is used.
#[derive(Clone, Copy, Default)]
pub struct Grip {
    pub hovered: bool,
    /// A finger rests on it: that drags its row, as moving at once would scroll the list.
    pub held: bool,
}

/// The handle of a row that is about the song `title`. It is quiet unless it is `lit`. Only the pointer can use it, so
/// Tab goes past it: keys and the menu move songs too.
pub fn grip(ui: &mut Ui<'_>, title: &str, lit: bool) -> Grip {
    let t = ui.theme();
    let quiet = Theme { foreground: t.muted_foreground, ..t };
    ui.with_theme(if lit { t } else { quiet }, |ui| {
        let grip = ui.button(format_args!("Drag {title}")).icon(IconName::GripVertical);
        let grip = grip.icon_only().ghost().small().tab_stop(false).tooltip("Drag to move").response();
        Grip { hovered: grip.hovered(), held: ui.input().touch && grip.secondary_clicked() }
    })
}
