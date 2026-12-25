//! The track that plays, large.

use cpui::accesskit::Role;
use cpui::{FontWeight, Response, Ui};

use super::cover::{cover, cover_with};
use super::like_button::{LikeButton, SongEvent};
use super::link_text::{Look, Words, album_words, link_text, playing_artists, queue_artists};
use super::menus::player::list_name;
use super::play_cover::{CoverUse, cover_button};
use super::pressable::{Pressable, Pressed};
use crate::state::client::Playback;
use crate::state::covers::Art;
use crate::state::library::Source;
use crate::state::queue::QueueTrack;
use crate::theme::{self, DISPLAY, growth, size, space, text};

/// What happened to the line about the next song, and the artist in it that was clicked.
pub type NextLine = (Pressed, Option<Source>);

const UNKNOWN: &str = "Unknown song";

pub struct TrackStage<'a> {
    pub now: &'a Playback,
    pub art: &'a Art,
    /// Width and height of the cover.
    pub side: f32,
    /// That of the names.
    pub width: f32,
    pub liked: bool,
    /// The list that it comes from, if that can be shown.
    pub from: Option<&'a Source>,
    /// What plays after it, if that is known, with its cover.
    pub after: Option<(&'a QueueTrack, &'a Art)>,
}

impl TrackStage<'_> {
    /// The page of its album, else the list that plays.
    fn page(&self) -> Option<Source> {
        let now = self.now;
        let album = now.album.as_deref().filter(|album| now.file.is_some() && !album.is_empty());
        let by = now.album_artist.as_deref().unwrap_or_default();
        let album = album.and_then(|album| album_words(album, by).pop()?.to);
        album.or_else(|| self.from.cloned())
    }

    /// The cover, with the page that a click on it leads to. Returns its button, if there is such a page.
    pub fn cover(&self, ui: &mut Ui<'_>) -> Option<(Response, Source)> {
        let (now, side) = (self.now, self.side);
        let title = now.title.as_deref().unwrap_or(UNKNOWN);
        let of = now.album.as_deref().unwrap_or(title);
        let shadow = ui.theme().shadow;
        let around = ui.column().size(side, side).rounded(theme::cover_radius(side));
        around.shadow(32, 10, shadow).children(|ui| {
            let name = now.cover_name().unwrap_or(title);
            let Some(page) = self.page() else {
                cover_with(ui, self.art, name, side, &format!("Cover of {of}"), |_| {});
                return None;
            };
            let label = format!("Open {}", list_name(&page));
            let button = cover_button(ui, (self.art, name, side), CoverUse::Open, &label, true);
            Some((button, page))
        })
    }

    /// Title, artist and, where there is room, album. A title in `lines` lines at most. Returns
    /// what was clicked.
    pub fn names(&self, ui: &mut Ui<'_>, lines: u32) -> Option<SongEvent> {
        ui.row().w(self.width).gap(space::SMALL).items_center().children(|ui| {
            let opened = self.words(ui, lines).map(SongEvent::Open);
            let used = self.now.can_be_liked() && LikeButton::playing(self.liked, self.now.preview).show(ui);
            opened.or(used.then_some(SongEvent::Like(!self.liked)))
        })
    }

    fn words(&self, ui: &mut Ui<'_>, lines: u32) -> Option<Source> {
        let now = self.now;
        let small = self.side < 300.0;
        ui.column().w_fill().gap(space::HAIR).children(|ui| {
            let size = if small { text::DISPLAY_SMALL } else { text::DISPLAY };
            let opened = self.title(ui, size, lines);
            let color = ui.theme().foreground;
            let look = Look { color, weight: FontWeight::MEDIUM, ..Look::quiet(ui) };
            let (artist, _) = link_text(ui, &playing_artists(now), look);
            let place = Some(self.place()).filter(|words| !words.is_empty() && lines > 1);
            let place = place.and_then(|words| {
                let look = Look::quiet(ui);
                ui.key("album", |ui| link_text(ui, &words, look).0)
            });
            artist.or(place).or(opened)
        })
    }

    /// The title, which leads to the same page as the cover. A long word in it does not make it wider.
    fn title(&self, ui: &mut Ui<'_>, size: f32, lines: u32) -> Option<Source> {
        let page = self.page();
        let lit = page.is_some() && ui.local("lit", || false);
        let ((), area) = ui.row().w_fill().overflow_hidden().children_with_response(|ui| {
            let accent = ui.theme().accent;
            let name = ui.text(self.now.title.as_deref().unwrap_or(UNKNOWN)).font(DISPLAY).font_bold();
            let name = name.text_size(size).line_height(size * 1.1).letter_spacing(-0.3);
            let name = name.when(lit, |name| name.text_color(accent));
            if lines == 1 { name.truncate() } else { name.line_clamp(lines) }.w_fill();
        });
        if area.hovered() != lit && page.is_some() {
            ui.local_mut("lit", || false, |kept| *kept = !lit);
            ui.request_repaint();
        }
        page.filter(|_| area.clicked())
    }

    /// The album, and the list that plays. An album that plays is not named twice.
    fn place(&self) -> Vec<Words> {
        let now = self.now;
        let mut words = match now.album.as_deref().filter(|album| !album.is_empty()) {
            None => Vec::new(),
            Some(album) if now.file.is_none() => vec![Words::plain(album)],
            Some(album) => album_words(album, now.album_artist.as_deref().unwrap_or_default()),
        };
        if let Some(from) = self.from.filter(|from| words.iter().all(|it| it.to.as_ref() != Some(*from))) {
            words.push(Words::plain(if words.is_empty() { "from " } else { " · from " }));
            words.push(Words { text: list_name(from), to: Some(from.clone()) });
        }
        words
    }

    /// What comes next, for a line below: a press on it is to play it now.
    pub fn next(&self, ui: &mut Ui<'_>) -> Option<NextLine> {
        let (track, art) = self.after?;
        let name = format!("Play now: {}", track.title);
        let line = Pressable {
            role: Role::Button,
            name: &name,
            about: "Next",
            height: size::STAGE_NEXT_ROW.max(size::TWO_LINES * growth(&ui.theme())),
            chosen: false,
        };
        let mut opened = None;
        let pressed = ui.column().w(self.width).children(|ui| {
            line.show(ui, |ui| {
                ui.row().fill().gap(space::MEDIUM).items_center().children(|ui| {
                    cover(ui, art, track.file.as_deref().unwrap_or(&track.label), size::COVER_ROW);
                    ui.column().w_fill().gap(space::HAIR).items_start().children(|ui| {
                        ui.text("Next").muted().text_sm();
                        opened = self.next_names(ui, track);
                    });
                });
            })
        });
        ui.tooltip(&pressed.whole, "Play it now");
        Some((pressed, opened))
    }

    /// Its title and artists on one line.
    fn next_names(&self, ui: &mut Ui<'_>, track: &QueueTrack) -> Option<Source> {
        let mut words = vec![Words::plain(&track.title)];
        if !track.artist.is_empty() {
            words.push(Words::plain(", "));
            words.extend(queue_artists(track));
        }
        let look = Look { color: ui.theme().foreground, ..Look::quiet(ui) };
        link_text(ui, &words, look).0
    }
}
