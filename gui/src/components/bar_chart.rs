//! Bars beside each other, for what is counted by hour, weekday, month or decade.

use cpui::accesskit::Role;
use cpui::{Rect, Sizing, Ui};

use crate::text::count_plays;
use crate::theme::{size, space};

/// One bar.
pub struct Bar {
    /// What is written below it; may be empty where the others tell enough.
    pub label: String,
    /// What it stands for, in full.
    pub name: String,
    pub plays: u64,
}

/// `bars` as high as they were played; the highest has the accent. `about` says what they are.
pub fn bar_chart(ui: &mut Ui<'_>, about: &str, bars: &[Bar]) {
    let low = ui.window_size().1 < size::ROOMY_FROM;
    let height = if low { size::CHART_LOW } else { size::CHART };
    let most = bars.iter().map(|bar| bar.plays).max().unwrap_or_default().max(1);
    ui.row().w_fill().gap(space::TIGHT).items_end().children(|ui| {
        for (i, bar) in bars.iter().enumerate() {
            let said = format!("{}: {}", bar.name, count_plays(bar.plays as usize));
            ui.key(i, |ui| {
                let column = ui.column().w_fill().gap(space::TIGHT).items_center();
                let ((), area) = column.children_with_response(|ui| {
                    let canvas = ui.canvas(Sizing::FILL, height).pointer_events_none();
                    canvas.aria_role(Role::Image).aria_label(format_args!("{about}, {said}")).paint(|p| {
                        let (w, h) = p.size();
                        let t = *p.theme();
                        let tall = (h * bar.plays as f32 / most as f32).max(size::BAR / 2.0);
                        let color = if bar.plays == most { t.accent } else { t.border_strong };
                        p.rounded(Rect::new(0.0, h - tall, w, tall), space::TIGHT.min(tall / 2.0), color);
                    });
                    ui.text(if bar.label.is_empty() { " " } else { &bar.label }).muted().text_sm();
                });
                ui.tooltip(&area, &said);
            });
        }
    });
}
