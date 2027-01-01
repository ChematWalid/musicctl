//! The recommendation playlists of each day.

use cpui::Ui;

use crate::components::daily_row::{DailyEvent, daily_row, today_card};
use crate::components::loaded::loaded;
use crate::state::covers::Art;
use crate::state::daily::{Daily, Today};
use crate::state::library::{Playlist, Source};
use crate::state::shared::Shared;
use crate::theme::{size, space};

/// Today's playlist, or how to get one. Returns whether its button is the one that stands out.
pub fn today(ui: &mut Ui<'_>, shared: &mut Shared, daily: &mut Daily) -> bool {
    let Some(today) = daily.today(shared) else { return false };
    let open = today.is_open();
    let art = match today {
        Today::Ready(day) => shared.playlist_cover(ui, &day.name, size::COVER_ROW),
        _ => Art::None,
    };
    let playlist = match today {
        Today::Ready(day) => playlist(shared, &day.name),
        _ => None,
    };
    let goes = match today {
        Today::Ready(day) => daily.goes(day),
        _ => None,
    };
    let event = ui.key("today", |ui| today_card(ui, &today, goes.as_deref(), (&art, playlist), false));
    carry_out(ui, shared, daily, event);
    open
}

fn playlist<'a>(shared: &'a Shared, name: &str) -> Option<&'a Playlist> {
    shared.known_playlists().iter().find(|playlist| playlist.name == name)
}

/// Today's and the older ones.
pub fn show(ui: &mut Ui<'_>, shared: &mut Shared, daily: &mut Daily) {
    today(ui, shared, daily);
    let mut event = None;
    loaded(ui, &daily.days, |ui, known| {
        let ((), area) = ui.scroll().fill().gap(space::TIGHT).children_with_response(|ui| {
            for day in known.days.iter().filter(|day| !day.today) {
                let art = shared.playlist_cover(ui, &day.name, size::COVER_ROW);
                let about = (&art, playlist(shared, &day.name));
                let goes = daily.goes(day);
                event = ui.key(&day.name, |ui| daily_row(ui, day, goes.as_deref(), about)).or(event.take());
            }
        });
        shared.here.scrolled.keep(ui, &area);
    });
    carry_out(ui, shared, daily, event);
}

/// Does what was asked of these playlists.
pub fn carry_out(ui: &mut Ui<'_>, shared: &mut Shared, daily: &mut Daily, event: Option<DailyEvent>) {
    match event {
        Some(DailyEvent::Play(name)) => shared.play_playlist(ui, &name, &[]),
        Some(DailyEvent::Open(name)) => shared.later(ui, |model, ui| model.open(ui, Source::Playlist(name))),
        Some(DailyEvent::Make) => daily.make_today(ui, shared),
        Some(DailyEvent::Asked(name, action)) => {
            shared.later(ui, move |model, ui| model.on_playlist(ui, &name, action));
        }
        Some(DailyEvent::Enable) => daily.turn_on(ui, shared, None),
        None => {}
    }
}
