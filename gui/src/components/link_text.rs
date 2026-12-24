//! Names that lead to their page: quiet text, underlined under the pointer.

use cpui::{Color, Element, Font, FontWeight, Response, RichText, Theme, Ui};

use super::cut_text::is_cut;
use super::own_keys::pass_press;
use crate::state::client::Playback;
use crate::state::library::Source;
use crate::state::queue::QueueTrack;

/// Some words, and the page that they lead to.
#[derive(Clone, Debug, PartialEq)]
pub struct Words {
    pub text: String,
    pub to: Option<Source>,
}

impl Words {
    pub fn plain(text: impl Into<String>) -> Words {
        Words { text: text.into(), to: None }
    }

    fn artist(name: &str) -> Words {
        Words { text: name.to_owned(), to: Some(Source::Artist(name.to_owned())) }
    }
}

/// The artists of a song: a link for each of `artists`, else one for the whole text.
pub fn artist_words(artist: &str, artists: &[String]) -> Vec<Words> {
    match artists {
        [] | [_] if artist.is_empty() => Vec::new(),
        [] | [_] => vec![Words::artist(artist)],
        several => listed(several, Words::artist),
    }
}

/// Those of the song in the player: links if the library has it.
pub fn playing_artists(now: &Playback) -> Vec<Words> {
    let artist = now.artist.as_deref().unwrap_or_default();
    if now.file.is_some() { artist_words(artist, &now.artists) } else { vec![Words::plain(artist)] }
}

/// Those of a song in what plays next.
pub fn queue_artists(track: &QueueTrack) -> Vec<Words> {
    match &track.file {
        _ if track.artist.is_empty() => Vec::new(),
        Some(_) => artist_words(&track.artist, &track.artists),
        None => vec![Words::plain(&track.artist)],
    }
}

/// The names of playlists, a link for each.
pub fn playlist_words(names: &[String]) -> Vec<Words> {
    listed(names, |name| Words { text: name.to_owned(), to: Some(Source::Playlist(name.to_owned())) })
}

/// The words for all of `names`, with commas between them.
fn listed(names: &[String], words: impl Fn(&str) -> Words) -> Vec<Words> {
    let mut all = Vec::new();
    for name in names {
        if !all.is_empty() {
            all.push(Words::plain(", "));
        }
        all.push(words(name));
    }
    all
}

/// The name of an album.
pub fn album_words(album: &str, album_artist: &str) -> Vec<Words> {
    if album.is_empty() {
        return vec![Words::plain("Unknown album")];
    }
    let to = Source::Album { artist: album_artist.to_owned(), album: album.to_owned() };
    vec![Words { text: album.to_owned(), to: Some(to) }]
}

/// How large words are. The text size of the system is on top of all three.
#[derive(Clone, Copy)]
pub enum Letters {
    Small,
    Body,
    /// So many pixels at the usual text size.
    Large(f32),
}

impl Letters {
    /// In pixels, as they are drawn.
    fn drawn(self, theme: &Theme) -> f32 {
        match self {
            Letters::Small => theme.font_size_sm,
            Letters::Body => theme.font_size,
            Letters::Large(size) => theme.text_size(size),
        }
    }
}

/// How the words look, and how the keyboard gets to them.
#[derive(Clone, Copy)]
pub struct Look {
    pub size: Letters,
    pub color: Color,
    pub weight: FontWeight,
    /// Whether Tab stops at each link.
    pub tab_stop: bool,
}

impl Look {
    /// For what is less important than the text around it.
    pub fn quiet(ui: &Ui<'_>) -> Look {
        let t = ui.theme();
        Look { size: Letters::Body, color: t.muted_foreground, weight: FontWeight::NORMAL, tab_stop: true }
    }

    /// For the name of a thing in a row that has a button for its page too, where Tab stops.
    pub fn name(ui: &Ui<'_>) -> Look {
        let color = ui.theme().foreground;
        Look { color, weight: FontWeight::MEDIUM, tab_stop: false, ..Look::quiet(ui) }
    }

    /// The same in small letters.
    pub fn small(ui: &Ui<'_>) -> Look {
        Look { size: Letters::Small, ..Look::quiet(ui) }
    }

    /// For the row of a table, which is one stop for Tab: its menu or Enter lead to the same pages.
    pub fn in_row(self) -> Look {
        Look { tab_stop: false, ..self }
    }
}

/// `words` on one line, cut where there is no room. Returns the page of the one that was clicked, and the
/// area.
pub fn link_text(ui: &mut Ui<'_>, words: &[Words], look: Look) -> (Option<Source>, Response) {
    let whole: String = words.iter().map(|words| words.text.as_str()).collect();
    let cut = is_cut(ui, &whole, Font::ui(look.size.drawn(&ui.theme())).weight(look.weight));
    let (clicked, area) = line(ui, words, look).truncate().tab_stop(look.tab_stop).key_with_response();
    pass_press(ui, &area);
    if cut {
        ui.tooltip(&area, &whole);
    }
    (clicked, area)
}

/// `words` on as many lines as they need, which can be selected. Returns the page of the one that was clicked.
pub fn link_paragraph(ui: &mut Ui<'_>, words: &[Words]) -> Option<Source> {
    let look = Look::quiet(ui);
    line(ui, words, look).w_fill().selectable().clicked_key()
}

fn line<'u, 'a>(ui: &'u mut Ui<'a>, words: &[Words], look: Look) -> Element<'u, 'a, RichText<Source>> {
    let line = ui.rich_text(|line| {
        for Words { text, to } in words {
            let run = match to {
                Some(source) => line.link(text, source.clone()),
                None => line.text(text),
            };
            run.text_color(look.color).font_weight(look.weight);
        }
    });
    match look.size {
        Letters::Small => line.text_sm(),
        Letters::Body => line,
        Letters::Large(size) => line.text_size(size),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_artist_that_the_tags_name_is_a_link() {
        let links = |artist: &str, artists: &[&str]| -> Vec<String> {
            let artists: Vec<_> = artists.iter().map(|name| (*name).to_owned()).collect();
            artist_words(artist, &artists).into_iter().filter(|w| w.to.is_some()).map(|w| w.text).collect()
        };
        assert_eq!(links("A, B", &["A", "B"]), ["A", "B"]);
        assert_eq!(links("A & B", &["A & B"]), ["A & B"]);
        assert_eq!(links("A feat. B", &[]), ["A feat. B"]);
        assert!(links("", &[]).is_empty());
        assert_eq!(album_words("", "A"), [Words::plain("Unknown album")]);
    }
}
