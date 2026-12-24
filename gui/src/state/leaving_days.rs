//! What becomes of the playlist of a day: when its songs go, and how it is saved.

use cpui::Ui;
use serde_json::Value;

use super::daily::{Daily, Day};
use super::library::Source;
use super::message::message;
use super::shared::Shared;
use crate::args;
use crate::text::long_day;

const INCLUDE: &str = "Include the days that are there";

impl Daily {
    pub fn day(&self, name: &str) -> Option<&Day> {
        self.days.value.as_ref()?.days.iter().find(|day| day.name == name)
    }

    /// When the songs of `day` go, in words; `None` if they stay.
    pub fn goes(&self, day: &Day) -> Option<String> {
        let date = self.days.value.as_ref()?.goes_on.get(&day.name)?;
        Some(match self.is_on() {
            true => format!("Goes on {}", long_day(date)),
            false => "Goes when newer ones are made".to_owned(),
        })
    }

    /// Asks for the name under which the day `name` becomes a playlist like any other.
    pub fn ask_to_save(&self, ui: &mut Ui<'_>, shared: &mut Shared, name: &str) {
        let Some(day) = self.day(name) else { return };
        let (day, new) = (day.name.clone(), format!("Recommendations {}", day.made_on));
        shared.prompt(ui, "Save this playlist and its songs", "Name", new, "Save", move |model, ui, new| {
            let args = args!["recommend", "keep", format!("--as={new}"), "--", day.as_str()];
            model.shared.edit_then(ui, &new, args, format!("Saved as {new}"), move |model, ui, new| {
                model.daily.days.reload();
                if model.browse.source == Source::Playlist(day) {
                    model.open(ui, Source::Playlist(new));
                }
            });
        });
    }

    /// Offers that the days that are there go like new ones.
    pub fn offer_earlier(&self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let days = self.days.value.iter().flat_map(|known| &known.days);
        let days: Vec<_> = days.map(|day| long_day(&day.made_on)).collect();
        if days.is_empty() {
            return;
        }
        let text = format!("Otherwise their songs stay: {}.", days.join(", "));
        shared.ask(ui, format!("{INCLUDE}?"), text, "Include", |model, ui| {
            model.shared.call(
                ui,
                |client| client.command(&args!["recommend", "days", "--include-earlier"])?.data::<Value>(),
                |model, ui, result: Result<Value, String>| match result {
                    Ok(done) => {
                        model.daily.days.reload();
                        tell(ui, &done);
                    }
                    Err(error) => model.shared.error = Some(error.into()),
                },
            );
        });
    }
}

/// Says which days were included, and of which that cannot be.
fn tell(ui: &mut Ui<'_>, done: &Value) {
    let names = |key: &str| {
        let names = done[key].as_array().into_iter().flatten().filter_map(Value::as_str);
        names.collect::<Vec<_>>().join(", ")
    };
    let (included, unknown) = (names("included"), names("unknown"));
    let text =
        if included.is_empty() { "No day was included".to_owned() } else { format!("Included: {included}") };
    let toast = message(ui, text).success();
    if !unknown.is_empty() {
        let why = format!("Nobody noted which songs these downloaded, so their songs stay: {unknown}");
        toast.description(why).persistent();
    }
}
