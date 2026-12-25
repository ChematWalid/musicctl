//! A line in a font that is chosen, drawn beside the GUI: that has only the fonts that it started with.

use cpui::{App, Bitmap, Color, Context, FontSpec, Offscreen, Theme, Ui};

use super::super::shared::Shared;
use crate::fonts::{Fonts, TITLES, why};
use crate::theme::{self, DISPLAY, size, space};

const WORDS: &str = "Für Elise, 0123456789";
const OTHERS: [&str; 2] = ["أغنية جميلة", "音楽を聴く"];
/// How many are kept.
const KEPT: usize = 8;

/// What a sample depends on.
#[derive(Clone, Debug, PartialEq)]
struct Wish {
    name: String,
    titles: bool,
    theme: Theme,
    scale: f32,
}

/// `None` is being drawn; an error says why the font cannot be used.
type Sample = Option<Result<Bitmap, String>>;

#[derive(Default)]
pub struct Samples(Vec<(Wish, Sample)>);

impl Samples {
    /// How the font `name` looks for `setting` in the colours of now. It is drawn on another thread.
    pub fn get(&mut self, ui: &Ui<'_>, shared: &Shared, setting: &str, name: &str) -> &Sample {
        let theme = Theme { motion: 0.0, ..ui.theme() };
        let wish = Wish { name: name.into(), titles: setting == TITLES, theme, scale: ui.scale_factor() };
        let known = self.0.iter().position(|(it, _)| *it == wish);
        let place = known.unwrap_or_else(|| {
            self.0.drain(..(self.0.len() + 1).saturating_sub(KEPT));
            self.0.push((wish.clone(), None));
            let draw = wish.clone();
            shared.call(
                ui,
                move |_| draw.drawn(),
                move |model, _, drawn| {
                    let samples = &mut model.themes.samples.0;
                    samples
                        .iter_mut()
                        .filter(|(it, _)| *it == wish)
                        .for_each(|(_, it)| *it = Some(drawn.clone()));
                },
            );
            self.0.len() - 1
        });
        &self.0[place].1
    }
}

impl Wish {
    fn drawn(mut self) -> Result<Bitmap, String> {
        let name = &self.name;
        if !name.is_empty() {
            FontSpec::Name(name.clone()).check().map_err(|error| why(name, error))?;
        }
        let fonts = Fonts { font: name.clone(), title_font: name.clone(), ..Fonts::default() };
        let (width, height) = size::FONT_SAMPLE;
        let target = Offscreen::with_fonts(
            width,
            theme::grown_by_text(&self.theme, height),
            self.scale,
            &theme::fonts(&fonts),
        );
        let mut target = target.map_err(|error| error.to_string())?;
        Context::new(self.theme).frame(&mut target, &mut self);
        let shot = target.snapshot();
        let rgba = |pixel: &u32| {
            let [_, r, g, b] = pixel.to_be_bytes();
            [r, g, b, u8::MAX]
        };
        let pixels: Vec<u8> = shot.pixels.iter().flat_map(rgba).collect();
        Bitmap::from_rgba(shot.width, shot.height, pixels).ok_or_else(|| "the sample is empty".into())
    }
}

impl App for Wish {
    fn ui(&mut self, ui: &mut Ui<'_>) {
        let background: Color = ui.theme().background;
        ui.column().fill().bg(background).gap(space::TIGHT).justify_center().children(|ui| {
            if self.titles {
                ui.title(WORDS).font(DISPLAY).font_bold().truncate();
            } else {
                ui.text(WORDS).truncate();
            }
            ui.row().gap(space::MEDIUM).children(|ui| {
                for words in OTHERS {
                    let text = ui.text(words);
                    if self.titles {
                        text.font(DISPLAY).font_bold()
                    } else {
                        text
                    };
                }
            });
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_sample_has_words_in_the_colours_of_the_theme() {
        let theme = Theme::dark();
        for titles in [false, true] {
            let drawn = Wish { name: String::new(), titles, theme, scale: 1.0 }.drawn().unwrap();
            let light = drawn.rgba().chunks(4).filter(|pixel| pixel[0] > 150).count();
            assert_eq!(drawn.size().0, size::FONT_SAMPLE.0 as u32);
            assert!((100..drawn.rgba().len() / 8).contains(&light), "{light}");
        }
        let gone = Wish { name: "No such font 9f3a".into(), titles: false, theme, scale: 1.0 }.drawn();
        assert!(gone.is_err_and(|why| why.contains("is not installed")));
    }
}
