//! Text on one line that is cut where there is no room, and then shown whole in a tooltip.

use cpui::{Element, Font, Sizing, Text, Ui};

/// `words` as wide as the column around it at most. `font` is what `style` makes it.
pub fn cut_text<'u, 'a>(
    ui: &'u mut Ui<'a>,
    words: &str,
    font: Font,
    style: impl FnOnce(Element<'u, 'a, Text>) -> Element<'u, 'a, Text>,
) {
    let cut = is_cut(ui, words, font);
    let text = style(ui.text(words).letter_spacing(cut_spacing(words))).truncate();
    drop(if cut { text.tooltip(words) } else { text });
}

/// A line of usual text that is cut.
pub fn cut_line(ui: &mut Ui<'_>, words: &str) {
    let font = Font::ui(ui.theme().font_size);
    cut_text(ui, words, font, |text| text);
}

/// Whether `words` are wider than the column around them, by the last frame.
pub fn is_cut(ui: &mut Ui<'_>, words: &str, font: Font) -> bool {
    let mut cut = false;
    ui.column().absolute().top(0).left(0).right(0).h(0).children(|ui| {
        ui.canvas(Sizing::FILL, 0).pointer_events_none().paint(|p| {
            let room = p.size().0;
            cut = room > 0.0 && p.measure(font, words) > room + 0.5;
        });
    });
    cut
}

/// CPUI 0.4.0 cuts text as if its letters stood apart, where joined ones (Arabic) are much narrower:
/// a third of the room stays empty. It measures the whole line when letters are spaced, so they are,
/// by far less than can be seen.
fn cut_spacing(text: &str) -> f32 {
    let joined = |c| matches!(c, '\u{600}'..='\u{8ff}' | '\u{fb50}'..='\u{fdff}' | '\u{fe70}'..='\u{feff}');
    if text.contains(joined) { 0.001 } else { 0.0 }
}
