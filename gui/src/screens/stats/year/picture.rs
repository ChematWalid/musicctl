//! A chapter as a picture file, drawn as on the page but without the window around it.

use cpui::{App, Bitmap, ClipboardImage, Color, Context, FileDialog, Gradient, Offscreen, Theme, Ui};

use super::tell;
use crate::components::menus::known::Known;
use crate::fonts::Fonts;
use crate::state::client::Client;
use crate::state::covers::Covers;
use crate::state::likes::Likes;
use crate::state::lyrics::SongLyrics;
use crate::state::message::message;
use crate::state::shared::Shared;
use crate::state::year::Chapter;
use crate::theme::{self, picture, space};

/// What is on the picture.
pub struct Card {
    year: i32,
    chapter: Chapter,
    theme: Theme,
    colours: [Color; 2],
    covers: Covers,
    likes: Likes,
    lyrics: SongLyrics,
    fonts: Fonts,
}

impl Card {
    /// `chapter` in the colours that it has on the page.
    pub fn of(ui: &Ui<'_>, year: i32, chapter: &Chapter, colours: [Color; 2], fonts: &Fonts) -> Card {
        Card {
            year,
            chapter: chapter.clone(),
            theme: Theme { motion: 0.0, ..ui.theme() },
            colours,
            covers: Covers::default(),
            likes: Likes::default(),
            lyrics: SongLyrics::default(),
            fonts: fonts.clone(),
        }
    }

    /// The PNG file. It finds where the covers are, then the covers, and is made with all of them.
    pub fn png(mut self, client: &dyn Client) -> Result<Vec<u8>, String> {
        let (width, height) = picture::SIZE;
        let target = Offscreen::with_fonts(width, height, picture::SCALE, &theme::fonts(&self.fonts));
        let mut target = target.map_err(|error| error.to_string())?;
        let mut context = Context::new(self.theme);
        loop {
            context.frame(&mut target, &mut self);
            if !self.covers.read_missing(client)? {
                break;
            }
        }
        let shot = target.snapshot();
        let rgba = |pixel: &u32| {
            let [_, r, g, b] = pixel.to_be_bytes();
            [r, g, b, u8::MAX]
        };
        let pixels: Vec<u8> = shot.pixels.iter().flat_map(rgba).collect();
        let image = Bitmap::from_rgba(shot.width, shot.height, pixels);
        let image = image.as_ref().and_then(ClipboardImage::from_bitmap).ok_or("the picture is empty")?;
        Ok(image.into_png())
    }
}

impl App for Card {
    fn ui(&mut self, ui: &mut Ui<'_>) {
        let [top, bottom] = self.colours;
        let known = Known { playlists: &[], likes: &self.likes, lyrics: &self.lyrics };
        let page = ui.column().fill().bg_gradient(Gradient::linear(180.0, top, bottom));
        page.p(space::WIDE).children(|ui| {
            ui.row().fill().gap(space::WIDE).items_center().justify_center().children(|ui| {
                tell(ui, (&mut self.covers, known), &self.chapter, picture::ROOM);
            });
            ui.row().w_fill().justify_center().children(|ui| {
                ui.text(format_args!("My {} in music", self.year)).muted();
            });
        });
    }
}

/// Lets the user choose where, and saves `card` there.
pub fn save_picture(ui: &mut Ui<'_>, shared: &mut Shared, card: Card) {
    let name = format!("{} {}.png", card.chapter.title, card.year);
    let dialog = FileDialog::save_file().title("Save as picture").file_name(name);
    shared.choose(ui, dialog, move |model, ui, files| {
        let file = files[0].clone();
        let shown = file.display().to_string();
        let write = move |client: &dyn Client| {
            let png = card.png(client)?;
            std::fs::write(&file, png).map_err(|error| error.to_string())
        };
        model.shared.call(ui, write, move |model, ui, saved| match saved {
            Ok(()) => drop(message(ui, format_args!("Saved the picture to {shown}")).success()),
            Err(why) => model.shared.error = Some(format!("The picture was not saved: {why}").into()),
        });
    });
}
