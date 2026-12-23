//! Songs that were not downloaded, each with the closest results to choose from.

use cpui::{IconName, Ui};

use crate::state::refused::{Choice, Refused};
use crate::text::clock;
use crate::theme::space;

#[derive(Clone, Debug, PartialEq)]
pub enum RefusedEvent {
    /// Download this one for the song.
    Add(Refused, Choice),
    /// Show it in the browser.
    Open(String),
    /// Take the song off the list.
    Forget(Refused),
}

/// `busy` says whether something is being added for a song. Only if `forget`, a song can be taken off the list.
pub fn refused_songs(
    ui: &mut Ui<'_>,
    songs: &[&Refused],
    forget: bool,
    busy: impl Fn(&Refused) -> bool,
) -> Option<RefusedEvent> {
    let mut event = None;
    for song in songs {
        ui.key((&song.song, &song.playlist), |ui| {
            event = one(ui, song, forget, busy(song)).or(event.take());
        });
    }
    event
}

fn one(ui: &mut Ui<'_>, song: &Refused, forget: bool, busy: bool) -> Option<RefusedEvent> {
    let mut event = None;
    ui.column().w_fill().p(space::MEDIUM).gap(space::SMALL).bordered().rounded_md().children(|ui| {
        ui.row().w_fill().gap(space::SMALL).items_start().children(|ui| {
            ui.column().w_fill().gap(space::HAIR).items_start().children(|ui| {
                ui.text(&song.song).font_medium().selectable();
                ui.text(&song.why).muted().text_sm().selectable();
                ui.text(format_args!("For {}", song.playlist)).muted().text_sm();
            });
            if forget {
                let close = ui.button(format_args!("Forget {}", song.song)).icon(IconName::Close);
                if close.icon_only().ghost().tooltip("Take it off this list").clicked() {
                    event = Some(RefusedEvent::Forget(song.clone()));
                }
            }
        });
        let choices = song.choices();
        if choices.is_empty() && !song.skipped {
            ui.text("Nothing close to it was found.").muted().text_sm();
        }
        for (i, choice) in choices.iter().enumerate() {
            ui.key(i, |ui| event = line(ui, song, choice, busy).or(event.take()));
        }
    });
    event
}

fn line(ui: &mut Ui<'_>, song: &Refused, choice: &Choice, busy: bool) -> Option<RefusedEvent> {
    let mut event = None;
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        ui.column().w_fill().items_start().children(|ui| {
            ui.text(&choice.title).selectable();
            let length = if choice.seconds > 0 { clock(choice.seconds.into()) } else { String::new() };
            let about = [choice.channel.as_str(), &length, &choice.why];
            let about: Vec<_> = about.into_iter().filter(|part| !part.is_empty()).collect();
            if !about.is_empty() {
                ui.text(about.join(" · ")).muted().text_sm();
            }
        });
        // One without an address can only be told.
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
