//! What can be asked on Home, and how it is done.

use cpui::{FileDialog, Ui};
use serde_json::Value;

use super::Around;
use crate::args;
use crate::components::daily_row::DailyEvent;
use crate::components::first_steps::FirstStep;
use crate::components::playlist_card::CardEvent;
use crate::components::resume_row::ResumeEvent;
use crate::components::suggestion_row::SuggestionEvent;
use crate::components::track_actions::TrackAction;
use crate::nav::{Command, Page};
use crate::screens::all_playlists::on_card;
use crate::screens::discover::daily;
use crate::state::home::{Home, Items};
use crate::state::library::{Kind, Source, Track};
use crate::state::pipeline::{pick, quote};
use crate::state::playlists::Target;
use crate::state::queue::{Place, Queue};
use crate::state::shared::Shared;
use crate::state::suggestions::{Suggestion, Suggestions};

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
        action: TrackAction,
    },
    Open(Source),
    PlayAll(Source),
    /// All that is like these.
    More(Items),
    First(FirstStep),
}

impl Asked {
    pub fn carry_out(self, ui: &mut Ui<'_>, shared: &mut Shared, around: &mut Around<'_>) {
        match self {
            Asked::Resume(ResumeEvent::Toggle, _, true) => around.player.toggle(ui, shared),
            Asked::Resume(ResumeEvent::Toggle, _, false) => {
                shared.play(ui, args!["play", "--resume", "--background"]);
            }
            Asked::Resume(ResumeEvent::Open, source, _) => {
                source.into_iter().for_each(|it| open(ui, shared, it))
            }
            Asked::Daily(event) => daily::carry_out(ui, shared, around.daily, Some(event)),
            Asked::Playlist(name, event) => on_card(ui, shared, around.dialogs, name, event),
            Asked::Suggestion(song, event) => on_suggestion(ui, shared, around.suggestions, song, event),
            Asked::Refresh => Home::find(ui, shared, around.suggestions),
            Asked::Allow(allowed) => around.home.allow(ui, shared, allowed),
            Asked::Song { section, place, song, action } => {
                on_song(ui, shared, (&section, place), &song, action);
            }
            Asked::Open(source) => open(ui, shared, source),
            Asked::PlayAll(source) => shared.play_source(ui, &source),
            Asked::More(items) => more(ui, shared, &items),
            Asked::First(step) => first(ui, shared, step),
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
        FirstStep::Folder => {
            let dialog = FileDialog::open_folder().title("Where are your songs?");
            shared.choose(ui, dialog, |model, ui, folder| {
                // A string of JSON is also one of TOML.
                let folder = Value::from(folder[0].to_string_lossy()).to_string();
                let args = args!["config", "set", "--", "paths.tracks_dir", folder];
                model.shared.save_setting(ui, args, "This is your library now".into());
            });
        }
    }
}

fn on_suggestion(
    ui: &mut Ui<'_>,
    shared: &mut Shared,
    suggestions: &mut Suggestions,
    song: Suggestion,
    event: SuggestionEvent,
) {
    match event {
        SuggestionEvent::Preview => suggestions.preview(ui, shared, &song.url),
        SuggestionEvent::Cancel => suggestions.cancel(ui, shared),
        SuggestionEvent::Stop => shared.control(ui, args!["stop"]),
        SuggestionEvent::Play => Suggestions::play(ui, shared, &song),
        SuggestionEvent::Add(target) => suggestions.add_to(ui, shared, vec![song.url], target),
        SuggestionEvent::Dismiss => suggestions.dismiss(ui, shared, &song),
        // Only Discover offers it: it has a place for what is found.
        SuggestionEvent::MoreLikeThis => {}
    }
}

/// `at` is the section, and the place of the song in it: what follows there plays next.
fn on_song(ui: &mut Ui<'_>, shared: &mut Shared, at: (&str, usize), song: &Track, action: TrackAction) {
    let only = || pick(&Source::Library, std::slice::from_ref(&song.file));
    match action {
        TrackAction::Play => {
            let (section, start) = (quote(at.0), at.1 + 1);
            let play = format!("play --background --start {start} --song {}", quote(&song.file));
            shared.play(ui, args!["query", "--", format!("home {section} | {play}")]);
        }
        TrackAction::Toggle => shared.later(ui, |model, ui| model.player.toggle(ui, &mut model.shared)),
        TrackAction::PlayOnly => shared.play_song(ui, &song.file),
        TrackAction::PlayNext => Queue::add(ui, shared, &only(), &song.title, Place::Next),
        TrackAction::Queue => Queue::add(ui, shared, &only(), &song.title, Place::End),
        TrackAction::Like(like) => shared.like(ui, vec![song.file.clone()], like),
        TrackAction::Add(Target::Existing(name)) => add(ui, shared, &only(), &name),
        TrackAction::Add(Target::New) => {
            let song = only();
            shared.prompt(ui, "New playlist", "Name", "", "Create", move |model, ui, name| {
                add(ui, &mut model.shared, &song, &name);
            });
        }
        TrackAction::Open(source) => open(ui, shared, source),
        // Only for the entries of a playlist, or several songs.
        TrackAction::PlayAll
        | TrackAction::Shuffle
        | TrackAction::Remove
        | TrackAction::Move(_)
        | TrackAction::MoveTo
        | TrackAction::Unpin
        | TrackAction::Deselect => {}
    }
}

/// Adds the songs that the pipeline `songs` picks to a playlist.
fn add(ui: &Ui<'_>, shared: &mut Shared, songs: &str, playlist: &str) {
    let pipeline = format!("{songs} | add -- {}", quote(playlist));
    shared.edit(ui, playlist, args!["query", "--", pipeline], format!("Added to {playlist}"));
}
