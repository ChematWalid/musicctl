//! What can be asked on Home, and how it is done.

use cpui::Ui;

use super::Around;
use crate::args;
use crate::components::daily_row::DailyEvent;
use crate::components::first_steps::FirstStep;
use crate::components::missing_library::MissingLibrary;
use crate::components::playlist_card::CardEvent;
use crate::components::resume_row::ResumeEvent;
use crate::components::suggestion_row::SuggestionEvent;
use crate::nav::{Command, Page};
use crate::screens::all_playlists::on_card;
use crate::screens::discover::{daily, on_suggestion};
use crate::screens::settings::library::choose_library;
use crate::screens::setup::SONGS;
use crate::state::asked::SongAction;
use crate::state::dragging::Dragged;
use crate::state::home::{Home, Items};
use crate::state::library::{Kind, Source, Track};
use crate::state::picked::Picked;
use crate::state::pipeline::quote;
use crate::state::shared::Shared;
use crate::state::suggestions::Suggestion;

pub enum Asked {
    /// Of the list that played last, with its page, or of what the player has (`true`).
    Resume(ResumeEvent, Option<Source>, bool),
    Daily(DailyEvent),
    /// Of the playlist of this name.
    Playlist(String, CardEvent),
    Suggestion(Suggestion, SuggestionEvent),
    /// Other recommended songs.
    Refresh,
    /// Whether songs may be recommended.
    Allow(bool),
    /// Of the song at `place` in a section, from 0.
    Song {
        section: String,
        place: usize,
        song: Box<Track>,
        action: SongAction,
    },
    /// Pause what plays, or go on.
    Toggle,
    /// Of all of an album.
    Album(Source, SongAction),
    /// The pointer carries this from now on.
    Drag(Picked),
    Open(Source),
    PlayAll(Source),
    /// All that is like these.
    More(Items),
    First(FirstStep),
    /// The review of a year.
    Year(i32),
    /// This page of the guide for a library.
    SetUp(usize),
    /// The folder of the library is not there.
    Missing(MissingLibrary),
}

impl Asked {
    pub fn carry_out(self, ui: &mut Ui<'_>, shared: &mut Shared, around: &mut Around<'_>) {
        match self {
            Asked::Toggle | Asked::Resume(ResumeEvent::Toggle, _, true) => around.player.toggle(ui, shared),
            Asked::Resume(ResumeEvent::Toggle, _, false) => {
                shared.play(ui, args!["play", "--resume", "--background"]);
            }
            Asked::Resume(ResumeEvent::Open, source, _) => {
                source.into_iter().for_each(|it| open(ui, shared, it))
            }
            Asked::Daily(event) => daily::carry_out(ui, shared, around.daily, Some(event)),
            Asked::Playlist(name, event) => on_card(ui, shared, name, event),
            Asked::Suggestion(song, event) => on_suggestion(ui, shared, around.suggestions, song, event),
            Asked::Refresh => drop(Home::find(ui, shared, around.suggestions)),
            Asked::Allow(allowed) => around.home.allow(ui, shared, allowed),
            Asked::Song { section, place, song, action } => {
                on_song(ui, shared, (&section, place), &song, action);
            }
            Asked::Album(source, action) => on_songs(ui, shared, Picked::all(source), action),
            Asked::Drag(picked) => shared.dragged = Some(Dragged::new(picked)),
            Asked::Open(source) => open(ui, shared, source),
            Asked::PlayAll(source) => shared.play_source(ui, &source),
            Asked::More(items) => more(ui, shared, &items),
            Asked::First(step) => first(ui, shared, step),
            Asked::SetUp(step) => set_up(ui, shared, step),
            Asked::Missing(MissingLibrary::Choose) => choose_library(ui, shared),
            Asked::Missing(MissingLibrary::TryAgain) => {
                shared.later(ui, |model, _| model.library_is_another());
            }
            Asked::Year(year) => shared.later(ui, move |model, _| model.open_year(Some(year))),
        }
    }
}

fn open(ui: &mut Ui<'_>, shared: &Shared, source: Source) {
    shared.later(ui, |model, ui| model.open(ui, source));
}

fn more(ui: &mut Ui<'_>, shared: &Shared, items: &Items) {
    let (page, kind) = match items {
        Items::Suggestions(_) => (Page::Discover, None),
        Items::Days(_) => (Page::Playlists, Some(Kind::Daily)),
        _ => (Page::Playlists, None),
    };
    shared.later(ui, move |model, _| {
        model.page = page;
        model.overview.kind = kind;
    });
}

fn first(ui: &mut Ui<'_>, shared: &mut Shared, step: FirstStep) {
    match step {
        FirstStep::Connect => ui.trigger(Command::Accounts),
        FirstStep::Link => ui.trigger(Command::AddSong),
        FirstStep::Folder => set_up(ui, shared, SONGS),
    }
}

/// Opens the guide at this page.
fn set_up(ui: &mut Ui<'_>, shared: &Shared, step: usize) {
    shared.later(ui, move |model, _| (model.setup.step, model.page) = (step, Page::Setup));
}

/// `at` is the section, and the place of the song in it: what follows there plays next.
fn on_song(ui: &mut Ui<'_>, shared: &mut Shared, at: (&str, usize), song: &Track, action: SongAction) {
    if action == SongAction::Play {
        let (section, start) = (quote(at.0), at.1 + 1);
        let play = format!("play --background --start {start} --song {}", quote(&song.file));
        shared.play(ui, args!["query", "--", format!("home {section} | {play}")]);
    } else {
        on_songs(ui, shared, Picked::song(song.into()), action);
    }
}

fn on_songs(ui: &mut Ui<'_>, shared: &Shared, picked: Picked, action: SongAction) {
    shared.later(ui, move |model, ui| model.on_songs(ui, &picked, action));
}
