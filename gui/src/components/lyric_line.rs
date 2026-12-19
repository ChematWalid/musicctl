//! A line of lyrics with its time.

use cpui::{Align, FontWeight, Response, Ui};

use crate::state::library::Line;
use crate::theme::text;

/// `sung` is the position in the track when the line is sung now. The response tells about clicks.
pub fn lyric_line(ui: &mut Ui<'_>, line: &Line, sung: Option<f64>) -> Response {
    let theme = ui.theme();
    let words = if line.text.is_empty() { "♪" } else { &line.text };
    let (_, shown) = ui
        .rich_text(|rich| {
            let Some(at) = sung else {
                rich.link(words, ()).text_color(theme.muted_foreground);
                return;
            };
            if line.words.is_empty() {
                rich.link(words, ()).text_color(theme.accent).font_weight(FontWeight::BOLD);
                return;
            }
            // Runs, not one text per word: only a whole line can be laid out right to left.
            let split = line.words.partition_point(|word| word.start <= at);
            for (words, color) in
                [(&line.words[..split], theme.accent), (&line.words[split..], theme.foreground)]
            {
                let text: String = words.iter().map(|word| word.text.as_str()).collect();
                if !text.is_empty() {
                    rich.link(text, ()).text_color(color).font_weight(FontWeight::BOLD);
                }
            }
        })
        .text_size(if sung.is_some() { text::LYRIC_SUNG } else { text::LYRIC })
        .text_align(Align::Center)
        .w_fill()
        .key_with_response();
    shown
}
