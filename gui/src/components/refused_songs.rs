//! Songs that were not downloaded, each with the closest results to choose from.

use cpui::{IconName, Ui};

use super::play_cover::play_cover;
use super::suggestion_row::{SuggestionEvent, listen};
use crate::nav::Command;
use crate::state::covers::Art;
use crate::state::refused::{Choice, Refused};
use crate::state::suggestions::{Progress, Suggestion};
use crate::text::clock;
use crate::theme::{size, space};

#[derive(Clone, Debug, PartialEq)]
pub enum RefusedEvent {
    /// Download this one for the song.
    Add(Refused, Choice),
    /// Stream this one.
    Preview(Choice),
    /// Give up the preview that is loading.
    Cancel,
    /// Stop the preview that plays.
    Stop,
    /// Show it in the browser.
    Open(String),
    /// Take the song off the list.
    Forget(Refused),
}

/// `busy` says whether something is being added for a song, and `look` how it is with a result, and its picture.
/// Only if `forget`, a song can be taken off the list.
pub fn refused_songs(
    ui: &mut Ui<'_>,
    songs: &[&Refused],
    forget: bool,
    busy: impl Fn(&Refused) -> bool,
    mut look: impl FnMut(&Ui<'_>, &Suggestion) -> (Progress, Art),
) -> Option<RefusedEvent> {
    let mut event = None;
    for song in songs {
        ui.key((&song.song, &song.playlist), |ui| {
            event = one(ui, song, forget, busy(song), &mut look).or(event.take());
        });
    }
    event
}

fn one(
    ui: &mut Ui<'_>,
    song: &Refused,
    forget: bool,
    busy: bool,
    look: &mut impl FnMut(&Ui<'_>, &Suggestion) -> (Progress, Art),
) -> Option<RefusedEvent> {
    let mut event = None;
    ui.column().w_fill().p(space::MEDIUM).gap(space::SMALL).bordered().rounded_md().children(|ui| {
        ui.row().w_fill().gap(space::SMALL).items_start().children(|ui| {
            ui.column().w_fill().gap(space::HAIR).items_start().children(|ui| {
                ui.text(&song.song).font_medium().selectable();
                ui.text(&song.why).muted().text_sm().selectable();
                ui.text(format_args!("For {}", song.playlist)).muted().text_sm();
            });
            if busy {
                ui.spinner();
                ui.text("Downloading…").muted().text_sm();
            }
            if forget {
                let close = ui.button(format_args!("Forget {}", song.song)).icon(IconName::Close);
                if close.icon_only().ghost().tooltip("Take it off this list").clicked() {
                    event = Some(RefusedEvent::Forget(song.clone()));
                }
            }
        });
        let choices = song.choices();
        if choices.is_empty() && !song.skipped && !song.later {
            nothing_close(ui, &song.song);
        }
        for (i, choice) in choices.iter().enumerate() {
            let (progress, art) = look(ui, &choice.suggestion());
            ui.key(i, |ui| event = line(ui, song, choice, busy, (&progress, &art)).or(event.take()));
        }
    });
    event
}

/// The user may know better.
fn nothing_close(ui: &mut Ui<'_>, song: &str) {
    let says = "Nothing close to it was found. If you know its link, you can add it yourself.";
    ui.text(says).muted().text_sm().w_fill();
    let add = ui.button("Add a song").outline().small();
    if add.aria_label(format_args!("Add a song: {song}")).clicked() {
        ui.trigger(Command::AddSong);
    }
}

/// A choice without an address can only be told.
fn line(
    ui: &mut Ui<'_>,
    song: &Refused,
    choice: &Choice,
    busy: bool,
    (progress, art): (&Progress, &Art),
) -> Option<RefusedEvent> {
    let mut event = None;
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        if !choice.url.is_empty() {
            event = hear(ui, choice, progress, art);
        }
        ui.column().w_fill().items_start().children(|ui| {
            ui.text(&choice.title).selectable();
            let about = facts(choice, progress);
            if !about.is_empty() {
                ui.text(about).muted().text_sm();
            }
        });
        if choice.url.is_empty() {
            return;
        }
        let of = [choice.title.as_str(), &choice.channel].join(" ");
        let add = ui.button("Add this one").icon(IconName::Download).outline().disabled(busy);
        if add.aria_label(format_args!("Add {}", of.trim_end())).clicked() {
            event = Some(RefusedEvent::Add(song.clone(), choice.clone()));
        }
        let open = ui.button(format_args!("Open {} in the browser", of.trim_end()));
        if open.icon(IconName::ExternalLink).icon_only().ghost().tooltip("Open in the browser").clicked() {
            event = Some(RefusedEvent::Open(choice.url.clone()));
        }
    });
    event
}

/// The buttons that play it.
fn hear(ui: &mut Ui<'_>, choice: &Choice, progress: &Progress, art: &Art) -> Option<RefusedEvent> {
    let button = listen(ui, &choice.title, progress);
    let on_cover = ui
        .key("cover", |ui| play_cover(ui, art, &choice.url, size::COVER_ROW, &choice.title, false).clicked());
    match button.or(on_cover.then_some(SuggestionEvent::Preview))? {
        SuggestionEvent::Cancel => Some(RefusedEvent::Cancel),
        SuggestionEvent::Stop => Some(RefusedEvent::Stop),
        _ => Some(RefusedEvent::Preview(choice.clone())),
    }
}

/// Who published it, how long it is, and what is different, or what its preview does.
fn facts(choice: &Choice, progress: &Progress) -> String {
    let length = if choice.seconds > 0 { clock(choice.seconds.into()) } else { String::new() };
    let now = match progress {
        Progress::Loading { .. } => "Loading…",
        Progress::Previewed { playing: true } => "Preview plays",
        Progress::Previewed { playing: false } => "Preview is paused",
        Progress::Blocked(why) => why,
        _ => &choice.why,
    };
    let known = [choice.channel.as_str(), &length, now].into_iter().filter(|part| !part.is_empty());
    known.collect::<Vec<_>>().join(" · ")
}
