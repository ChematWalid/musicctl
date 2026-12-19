//! A line of lyrics with its time.

use cpui::{Color, FontWeight, Response, Ui};

use crate::state::library::Line;

/// `sung` is the position in the track when the line is sung now. The response tells about clicks.
/// `unsung` is the colour of the others.
/// All lines have one size and weight, so that none moves when its turn comes.
pub fn lyric_line(ui: &mut Ui<'_>, line: &Line, sung: Option<f64>, (size, unsung): (f32, Color)) -> Response {
    let theme = ui.theme();
    let words = if line.text.is_empty() { "♪" } else { &line.text };
    let (_, shown) = ui
        .rich_text(|rich| {
            let Some(at) = sung else {
                rich.link(words, ()).text_color(unsung).font_weight(FontWeight::SEMIBOLD);
                return;
            };
            if line.words.is_empty() {
                rich.link(words, ()).text_color(theme.accent).font_weight(FontWeight::SEMIBOLD);
                return;
            }
            // Runs, not one text per word: only a whole line can be laid out right to left.
            let split = line.words.partition_point(|word| word.start <= at);
            for (words, color) in
                [(&line.words[..split], theme.accent), (&line.words[split..], theme.foreground)]
            {
                let text: String = words.iter().map(|word| word.text.as_str()).collect();
                if !text.is_empty() {
                    rich.link(text, ()).text_color(color).font_weight(FontWeight::SEMIBOLD);
                }
            }
        })
        .text_size(size)
        .line_height(size * 1.25)
        .w_fill()
        .key_with_response();
    shown
}
