//! How a section looks, by what is in it.

use cpui::{Date, IconName, Response, Ui};

use super::asked::Asked;
use crate::components::album_card::AlbumCard;
use crate::components::daily_row::today_card;
use crate::components::first_steps::ask_for_suggestions;
use crate::components::playlist_card::PlaylistCard;
use crate::components::problem::problem;
use crate::components::resume_row::ResumeRow;
use crate::components::shelf::{Shelf, ShelfEvent, waiting_row};
use crate::components::song_card::{Sign, SongCard, SongCardEvent};
use crate::components::suggestion_card::suggestion_card;
use crate::components::track_actions::{TrackAction, TrackActions};
use crate::state::client::State;
use crate::state::collections::Album;
use crate::state::covers::Art;
use crate::state::daily::{Daily, Today};
use crate::state::home::{Items, Resume, Section};
use crate::state::library::{Playlist, Source, Track};
use crate::state::player::Player;
use crate::state::shared::Shared;
use crate::state::suggestions::{FIND, Suggestion, Suggestions};
use crate::text::{ago, clock, count_tracks, date, long_day};
use crate::theme::{size, space};

/// Draws sections with what they need to know.
pub struct Drawer<'a> {
    pub shared: &'a mut Shared,
    pub suggestions: &'a Suggestions,
    pub daily: &'a Daily,
    pub player: &'a Player,
    /// The answer about recommended songs is being saved.
    pub answering: bool,
}

/// What was asked, and what the row itself wants.
type Done = (Option<Asked>, Option<ShelfEvent>);

/// Whether the arrows can go there.
pub fn has_cards(section: &Section) -> bool {
    match &section.items {
        Items::Resume(_) => false,
        Items::Days(playlists) | Items::Playlists(playlists) => !playlists.is_empty(),
        Items::Suggestions(songs) => !songs.is_empty(),
        Items::Songs(songs) => !songs.is_empty(),
        Items::Albums(albums) => !albums.is_empty(),
    }
}

impl Drawer<'_> {
    /// `enter`: the keyboard comes from another section.
    pub fn section(&mut self, ui: &mut Ui<'_>, section: &Section, enter: bool) -> Done {
        let shelf = Shelf { title: &section.title, about: &section.reason, more: None, enter };
        match &section.items {
            Items::Resume(resume) => (self.resume(ui, &section.title, resume), None),
            Items::Days(playlists) => self.days(ui, Shelf { more: Some("Show all"), ..shelf }, playlists),
            Items::Playlists(playlists) => {
                self.playlists(ui, &Shelf { more: Some("Show all"), ..shelf }, playlists, |_| None)
            }
            Items::Suggestions(_) if section.asks => {
                let (mut allowed, answering) = (None, self.answering);
                let above = |ui: &mut Ui<'_>| allowed = ask_for_suggestions(ui, answering);
                let went = shelf.show(ui, 0, |_| {}, above, no_card);
                (allowed.map(Asked::Allow), went)
            }
            Items::Suggestions(songs) => self.found(ui, shelf, songs, section.made),
            Items::Songs(songs) => self.songs(ui, &shelf, &section.id, songs),
            Items::Albums(albums) => self.albums(ui, &shelf, albums),
        }
    }

    /// The list to go on with; while music plays, that.
    fn resume(&mut self, ui: &mut Ui<'_>, title: &str, resume: &Resume) -> Option<Asked> {
        let now = &self.player.now;
        let live = now.player.is_some() && !now.preview;
        let playing = live && now.state == State::Playing;
        let place = match resume.seconds {
            0.0 => String::new(),
            seconds => format!(", at {}", clock(seconds)),
        };
        let left = format!("{} of {} left{place}", resume.left, count_tracks(resume.tracks));
        let mut about = format!("{} · {left}", resume.label);
        let (mut file, mut name) = (resume.file.clone(), resume.title.clone());
        let mut source = resume.source.as_ref().and_then(|source| source.page());
        if live {
            file = now.file.clone().unwrap_or_default();
            name = now.title.clone().unwrap_or_default();
            about = now.artist.clone().unwrap_or_default();
            source = self.player.source();
        }
        let source = source.filter(|source| self.shared.has(source));
        let art = self.shared.covers.track(ui, &file, size::COVER_HEADER_LOW);
        ui.column().w_fill().gap(space::SMALL).children(|ui| {
            ui.heading(if live { "Now" } else { title });
            let row = ResumeRow {
                art: &art,
                of: &file,
                title: &name,
                about: &about,
                playing,
                opens: source.is_some(),
            };
            row.show(ui).map(|event| Asked::Resume(event, source, live))
        })
    }

    /// Today's playlist large, or how to get one; the others small.
    fn days(&mut self, ui: &mut Ui<'_>, shelf: Shelf<'_>, playlists: &[Playlist]) -> Done {
        let there = playlists.first().is_some_and(|playlist| playlist.is_of(Date::today()));
        let shelf = Shelf { more: shelf.more.filter(|_| !playlists.is_empty()), ..shelf };
        let daily = self.daily;
        let offer = daily.today(self.shared).filter(|today| !there && !matches!(today, Today::Ready(_)));
        self.playlists(ui, &shelf, playlists, |ui| {
            if there {
                return None;
            }
            // As high as what is said there, also while that is not known.
            ui.column()
                .w_fill()
                .min_h(size::TRACK_ROW)
                .children(|ui| today_card(ui, &offer?, &Art::None).map(Asked::Daily))
        })
    }

    fn playlists(
        &mut self,
        ui: &mut Ui<'_>,
        shelf: &Shelf<'_>,
        playlists: &[Playlist],
        above: impl FnOnce(&mut Ui<'_>) -> Option<Asked>,
    ) -> Done {
        let (player, today) = (self.player, Date::today());
        let Shared { covers, editing, .. } = &mut *self.shared;
        let (mut asked, mut offered) = (None, None);
        let went = shelf.show(
            ui,
            playlists.len(),
            |_| {},
            |ui| offered = above(ui),
            |ui, i, tab_stop| {
                let playlist = &playlists[i];
                let art = covers.mosaic(ui, playlist.front.iter().map(String::as_str), size::COVER_CARD);
                let wide = playlist.is_of(today);
                let card = PlaylistCard {
                    playing: player.plays(&Source::Playlist(playlist.name.clone())),
                    width: if wide { 2.0 * size::CARD } else { size::CARD },
                    wide,
                    locked: *editing,
                    art: art.as_deref(),
                    tab_stop,
                    ..PlaylistCard::of(playlist, today)
                };
                let (event, area) = ui.key(&playlist.name, |ui| card.show(ui));
                if let Some(event) = event {
                    asked = Some(Asked::Playlist(playlist.name.clone(), event));
                }
                area
            },
        );
        (asked.or(offered), went)
    }

    /// Songs that are not in the library.
    fn found(&mut self, ui: &mut Ui<'_>, shelf: Shelf<'_>, songs: &[Suggestion], made: Option<f64>) -> Done {
        // As they are now: one may be downloaded or not wanted since.
        let known = self.suggestions.found.value.is_some();
        let songs: Vec<_> = songs
            .iter()
            .filter_map(|song| if known { self.suggestions.get(&song.url) } else { Some(song) })
            .collect();
        let searching = self.shared.jobs.runs(FIND) || self.suggestions.found.loading && songs.is_empty();
        let about = [shelf.about.to_owned(), made.map_or(String::new(), found_when)];
        let about = about.into_iter().filter(|part| !part.is_empty()).collect::<Vec<_>>().join(" · ");
        let shelf = Shelf { about: &about, more: Some("More"), ..shelf };
        let error = self.suggestions.found.error.as_deref();
        let (mut refresh, mut asked) = (false, None);
        let tools = |ui: &mut Ui<'_>| {
            let button = ui.button("Refresh").icon(IconName::Refresh).ghost().disabled(searching);
            refresh =
                button.focusable_when_disabled(true).aria_label("Find other recommended songs").clicked();
        };
        let above = |ui: &mut Ui<'_>| {
            if let Some(why) = error {
                problem(ui, why);
            } else if songs.is_empty() && searching {
                waiting_row(ui, WAITING);
            } else if songs.is_empty() {
                ui.text("Nothing new was found. “Refresh” looks again.").muted();
            }
        };
        let (suggestions, player) = (self.suggestions, self.player);
        let progress: Vec<_> =
            songs.iter().map(|song| suggestions.progress(song, self.shared, &player.now)).collect();
        let Shared { covers, playlists, .. } = &mut *self.shared;
        let playlists = playlists.value.as_deref().unwrap_or_default();
        let went = shelf.show(ui, songs.len(), tools, above, |ui, i, tab_stop| {
            let song = songs[i];
            let art = match (&song.file, &song.cover) {
                (_, Some(path)) => covers.at(ui, path, size::COVER_CARD),
                (Some(file), None) => covers.track(ui, file, size::COVER_CARD),
                (None, None) => Art::None,
            };
            let (event, area) =
                ui.key(&song.url, |ui| suggestion_card(ui, song, &progress[i], &art, playlists, tab_stop));
            if let Some(event) = event {
                asked = Some(Asked::Suggestion(song.clone(), event));
            }
            area
        });
        (asked.or(refresh.then_some(Asked::Refresh)), went)
    }

    fn songs(&mut self, ui: &mut Ui<'_>, shelf: &Shelf<'_>, id: &str, songs: &[Track]) -> Done {
        let current = self.player.current();
        let mut asked = None;
        let went = shelf.show(
            ui,
            songs.len(),
            |_| {},
            |_| {},
            |ui, i, tab_stop| {
                let song = &songs[i];
                let playing = current.filter(|(file, _)| *file == song.file).map(|(_, playing)| playing);
                let art = self.shared.covers.track(ui, &song.file, size::COVER_CARD);
                let (event, area) =
                    ui.key(&song.file, |ui| song_card(ui, song, &art, playing, self.shared, tab_stop));
                if let Some(action) = event {
                    asked = Some(Asked::Song {
                        section: id.to_owned(),
                        place: i,
                        song: Box::new(song.clone()),
                        action,
                    });
                }
                area
            },
        );
        (asked, went)
    }

    fn albums(&mut self, ui: &mut Ui<'_>, shelf: &Shelf<'_>, albums: &[Album]) -> Done {
        let mut asked = None;
        let went = shelf.show(
            ui,
            albums.len(),
            |_| {},
            |_| {},
            |ui, i, tab_stop| {
                let (album, source) = (&albums[i], albums[i].source());
                let art = self.shared.covers.track(ui, &album.file, size::COVER_CARD);
                let (note, playing) = (count_tracks(album.tracks), self.player.plays(&source));
                let card =
                    AlbumCard { source: &source, note: &note, art: &art, of: &album.file, playing, tab_stop };
                let (event, area) = ui.key((&album.name, &album.artist), |ui| card.show(ui));
                if let Some(event) = event {
                    asked = Some(match event {
                        SongCardEvent::Play => Asked::PlayAll(source),
                        SongCardEvent::Open => Asked::Open(source),
                        SongCardEvent::Menu(page) => Asked::Open(page),
                    });
                }
                area
            },
        );
        (asked, went)
    }
}

/// Grey cards while the first songs are looked for.
const WAITING: usize = 8;

/// For a row without cards.
fn no_card(_: &mut Ui<'_>, _: usize, _: bool) -> Response {
    unreachable!("there are no cards")
}

/// "Found on Monday 14 December"; nothing for today's, which need no words.
fn found_when(made: f64) -> String {
    match ago(made) {
        Some(_) if crate::text::now() - made < 86_400.0 => String::new(),
        _ => format!("Found on {}", long_day(&date(made))),
    }
}

/// A song of the library.
fn song_card(
    ui: &mut Ui<'_>,
    song: &Track,
    art: &Art,
    playing: Option<bool>,
    shared: &Shared,
    tab_stop: bool,
) -> (Option<TrackAction>, Response) {
    let liked = shared.likes.has(&song.file);
    let actions = TrackActions::of_song(song, liked, shared.editing, shared.known_playlists());
    let card = SongCard {
        title: &song.title,
        artist: &song.artist,
        note: "",
        sign: Sign::None,
        art,
        of: &song.file,
        playing,
        main: match playing {
            None => (IconName::Play, "Play", "Play from here"),
            Some(true) => (IconName::Pause, "Pause", "Pause"),
            Some(false) => (IconName::Play, "Resume", "Resume"),
        },
        more: (IconName::More, "More about", "More"),
        opens: false,
        tab_stop,
        menu: &|ui| actions.menu(ui),
    };
    let (event, area) = card.show(ui);
    let action = event.map(|event| match event {
        SongCardEvent::Menu(action) => action,
        _ if playing.is_some() => TrackAction::Toggle,
        _ => TrackAction::Play,
    });
    (action, area)
}
