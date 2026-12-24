//! The recommendation playlists of each day: a line about today's, and a row for each older one.

use cpui::{Button, Element, Font, FontWeight, IconName, Ui};

use super::cut_text::cut_text;
use super::daily_settings::when;
use super::link_text::{Look, Words, link_text};
use super::menus::playlist::PlaylistMenu;
use super::more_button::{more_button, row_menu};
use super::play_cover::{CoverUse, cover_button};
use super::remedy::remedies;
use crate::nav::Command;
use crate::state::asked::PlaylistAction;
use crate::state::covers::Art;
use crate::state::daily::{Day, Today};
use crate::state::library::{Playlist, Source};
use crate::state::problem::Action;
use crate::text::{count_tracks, day_title};
use crate::theme::{size, space, track_row};

/// What the user asked of these playlists.
#[derive(Clone, Debug, PartialEq)]
pub enum DailyEvent {
    /// The playlist of this name.
    Play(String),
    Open(String),
    /// Download today's.
    Make,
    /// Make one each day.
    Enable,
    /// Something else asked of the playlist of this name.
    Asked(String, PlaylistAction),
}

/// How it is with today's playlist, and what can be done about it. `art` is its cover, once it is there.
/// `quiet`: another button stands out.
pub fn today_card(
    ui: &mut Ui<'_>,
    today: &Today<'_>,
    goes: Option<&str>,
    (art, playlist): (&Art, Option<&Playlist>),
    quiet: bool,
) -> Option<DailyEvent> {
    match today {
        Today::Ready(day) => {
            let title = format!("Today's playlist · {}", count_tracks(day.tracks));
            let about = joined([&day.reason, goes.unwrap_or_default()]);
            with_menu(ui, playlist, |ui| day_line(ui, day, art, (&title, &about)))
        }
        Today::Making(progress) => {
            let of = |(done, total)| format!("{done} of {total}");
            let about = progress.map_or_else(|| "Songs are being downloaded.".to_owned(), of);
            line(ui, None, "Making today's playlist", &about, |ui| {
                ui.spinner();
                None
            })
        }
        Today::Missing(songs) => {
            let about = format!("It downloads about {} that you do not have.", count_tracks(*songs));
            line(ui, None, "Today's playlist is not made yet", &about, |ui| {
                let make = ui.button("Make today's playlist").icon(IconName::Download).large();
                used(make, quiet).then_some(DailyEvent::Make)
            })
        }
        Today::NothingYet(why, action) => nothing_yet(ui, why, *action),
        Today::Failed(why) => line(ui, None, "Today's playlist could not be made", why, |ui| {
            let again = ui.button("Try again").large().aria_label("Try again to make today's playlist");
            used(again, quiet).then_some(DailyEvent::Make)
        }),
        Today::Off { songs, without_timer } => offer(ui, *songs, when(*without_timer), quiet),
        Today::Saved => line(ui, None, "Today's playlist is saved", "It is among your playlists.", |_| None),
        Today::NotChosen => not_today(ui),
    }
}

/// Leads to what helps, and lets the user try again after that: that button does not stand out.
fn nothing_yet(ui: &mut Ui<'_>, why: &str, helps: Action) -> Option<DailyEvent> {
    line(ui, None, "Today's playlist is not made yet", why, |ui| {
        remedies(ui, &[helps]);
        let make = ui.button("Make today's playlist").icon(IconName::Download).large();
        used(make, true).then_some(DailyEvent::Make)
    })
}

/// Today is no chosen day: leads to where they are chosen.
fn not_today(ui: &mut Ui<'_>) -> Option<DailyEvent> {
    line(ui, None, "No playlist today", "The days are chosen in the settings.", |ui| {
        if ui.button("Settings").large().ghost().aria_label("Choose the days").clicked() {
            ui.trigger(Command::Settings);
        }
        None
    })
}

/// Offers to make one each day, of about this many songs.
fn offer(ui: &mut Ui<'_>, songs: usize, when: &str, quiet: bool) -> Option<DailyEvent> {
    let about =
        format!("Downloads about {} each day, {when}, based on what you play and like.", count_tracks(songs));
    line(ui, None, "A new playlist each day?", &about, |ui| {
        let on = ui.button("Turn on").large().aria_label("Turn on a new playlist each day");
        used(on, quiet).then_some(DailyEvent::Enable)
    })
}

/// Whether the button of the card was used; `quiet`: it does not stand out.
fn used(button: Element<'_, '_, Button>, quiet: bool) -> bool {
    if quiet { button.outline() } else { button.primary() }.clicked()
}

/// The playlist of an earlier day, called by its date: next week there is another "Monday".
pub fn daily_row(
    ui: &mut Ui<'_>,
    day: &Day,
    goes: Option<&str>,
    (art, playlist): (&Art, Option<&Playlist>),
) -> Option<DailyEvent> {
    let title = day_title(&day.weekday, &day.made_on, &ui.locale().months);
    let about = joined([&count_tracks(day.tracks), &day.reason, goes.unwrap_or_default()]);
    with_menu(ui, playlist, |ui| day_line(ui, day, art, (&title, &about)))
}

/// Those of `parts` that say something, in one line.
fn joined<const N: usize>(parts: [&str; N]) -> String {
    let said: Vec<_> = parts.into_iter().filter(|part| !part.is_empty()).collect();
    said.join(" · ")
}

/// Draws `row` with the menu of its `playlist`, once that is known.
fn with_menu(
    ui: &mut Ui<'_>,
    playlist: Option<&Playlist>,
    row: impl FnOnce(&mut Ui<'_>) -> Option<DailyEvent>,
) -> Option<DailyEvent> {
    let ((event, more), area) = ui.row().w_fill().items_center().children_with_response(|ui| {
        let event = ui.column().w_fill().children(row);
        (event, playlist.map(|playlist| more_button(ui, &playlist.name)))
    });
    let (Some(playlist), Some(more)) = (playlist, more) else { return event };
    let asked = row_menu(ui, &area, &more, || PlaylistMenu::of(playlist, false).menu()).event;
    asked.map(|action| DailyEvent::Asked(playlist.name.clone(), action)).or(event)
}

fn day_line(ui: &mut Ui<'_>, day: &Day, art: &Art, (title, about): (&str, &str)) -> Option<DailyEvent> {
    let mut opened = false;
    let event =
        line(ui, Some((art, &day.name, &mut opened)), title, about, |ui| open_buttons(ui, day, title));
    event.or(opened.then(|| DailyEvent::Open(day.name.clone())))
}

/// `picture` is a cover, the playlist that it is of, and whether that is to be opened; without one there is a
/// sign in its place, and `about` is a hint that is shown whole.
fn line(
    ui: &mut Ui<'_>,
    picture: Option<(&Art, &str, &mut bool)>,
    title: &str,
    about: &str,
    buttons: impl FnOnce(&mut Ui<'_>) -> Option<DailyEvent>,
) -> Option<DailyEvent> {
    let height = track_row(&ui.theme());
    ui.row().w_fill().min_h(height).gap(space::MEDIUM).items_center().children(|ui| {
        let (mut page, is_day) = (None, picture.is_some());
        match picture {
            Some((art, of, opened)) => {
                let label = format!("Show {title}");
                let picture = (art, of, size::COVER_ROW);
                *opened = cover_button(ui, picture, CoverUse::Open, &label, false).clicked();
                page = Some((Source::Playlist(of.to_owned()), opened));
            }
            None => {
                let place = ui.row().size(size::COVER_ROW, size::COVER_ROW).center().bg_muted().rounded_sm();
                place.children(|ui| drop(ui.icon(IconName::Sparkle)));
            }
        }
        let t = ui.theme();
        ui.column().w_fill().gap(space::HAIR).items_start().children(|ui| match page {
            Some((to, opened)) => {
                let words = Words { text: title.to_owned(), to: Some(to) };
                let look = Look::name(ui);
                *opened |= link_text(ui, &[words], look).0.is_some();
                cut_text(ui, about, Font::ui(t.font_size_sm), |text| text.muted().text_sm());
            }
            None => hint(ui, title, about),
        });
        if is_day {
            return buttons(ui);
        }
        ui.flow().gap(space::MEDIUM).justify_end().items_center().children(buttons)
    })
}

/// Words that are no row of a list: shown whole, on as many lines as they need.
fn hint(ui: &mut Ui<'_>, title: &str, about: &str) {
    ui.text(title).font_weight(FontWeight::MEDIUM).w_fill();
    if !about.is_empty() {
        ui.text(about).muted().text_sm().w_fill();
    }
}

/// `title` is what the playlist is called here.
fn open_buttons(ui: &mut Ui<'_>, day: &Day, title: &str) -> Option<DailyEvent> {
    let open = ui.button("Open").large().ghost().aria_label(format_args!("Open {title}")).clicked();
    let play = ui.button("Play").icon(IconName::Play).large().outline();
    let play = play.aria_label(format_args!("Play {title}")).disabled(day.tracks == 0).clicked();
    let save = ui.button("Save").large().ghost().aria_label(format_args!("Save {title}")).clicked();
    match (play, open) {
        _ if save => Some(DailyEvent::Asked(day.name.clone(), PlaylistAction::Keep)),
        (true, _) => Some(DailyEvent::Play(day.name.clone())),
        (_, true) => Some(DailyEvent::Open(day.name.clone())),
        _ => None,
    }
}
