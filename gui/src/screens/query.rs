//! Pipelines typed by hand, with their result or the error as the server words it.

use std::collections::BTreeSet;

use cpui::{IconName, Key, Ui};
use serde::Deserialize;
use serde_json::Value;

use crate::args;
use crate::components::facts::facts;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::components::option_row::option_row;
use crate::components::query_reference::{Language, query_reference};
use crate::components::track_table::TrackTable;
use crate::state::covers::Art;
use crate::state::envelope::read;
use crate::state::library::Track;
use crate::state::loaded::{Loaded, answer};
use crate::state::player::Player;
use crate::state::shared::Shared;
use crate::text::{count_tracks, scalar, words};
use crate::theme::{size, space};

/// Queries, what they do, and whether they only show something: those run with one click.
const EXAMPLES: [(&str, &str, bool); 5] = [
    ("from library sort by plays limit 20", "The 20 songs you play most", true),
    ("from library where plays:0 sort by added", "Songs you have never played, the newest first", true),
    ("from library where plays:0 | add \"Never played\"", "Puts them into a playlist", false),
    ("search love | play --background", "Plays every song about love", false),
    ("playlist create Mix; from library where year>=2020 limit 20 | add Mix", "Makes a new playlist", false),
];

#[derive(Default)]
pub struct Query {
    text: String,
    result: Loaded<Answer>,
    /// The query that gave the result.
    asked: String,
    help: Loaded<Language>,
    selection: BTreeSet<usize>,
    cursor: Option<usize>,
}

#[derive(Deserialize)]
#[serde(try_from = "Value")]
struct Answer {
    /// Of the last statement that has some.
    tracks: Option<Vec<Track>>,
    /// What each action did, in one line.
    actions: Vec<String>,
    /// What statements that are plain commands returned.
    commands: Vec<Value>,
}

impl TryFrom<Value> for Answer {
    type Error = serde_json::Error;

    /// One pipeline returns its tracks and actions, a program a list of `statements` with theirs.
    fn try_from(data: Value) -> Result<Answer, Self::Error> {
        let mut answer = Answer { tracks: None, actions: Vec::new(), commands: Vec::new() };
        let parts = match data.get("statements").and_then(Value::as_array) {
            Some(statements) => statements.iter().map(|s| s["data"].clone()).collect(),
            None => vec![data],
        };
        for mut part in parts {
            if part.get("tracks").is_some() {
                answer.tracks = Some(serde_json::from_value(part["tracks"].take())?);
                answer.actions.extend(part["actions"].as_array().into_iter().flatten().map(line));
            } else if !part.is_null() {
                answer.commands.push(part);
            }
        }
        Ok(answer)
    }
}

fn line(action: &Value) -> String {
    let facts = action.as_object().into_iter().flatten();
    let facts = facts.filter_map(|(key, value)| match key.as_str() {
        "action" => scalar(value).map(|name| words(&name)),
        _ => Some(format!("{}: {}", words(key).to_lowercase(), scalar(value)?)),
    });
    facts.collect::<Vec<_>>().join(" · ")
}

impl Query {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, player: &Player) {
        header(ui, "Query", "Ask your library questions and change many songs at once.");
        // Before the text box, which would take Enter for a new line.
        let mut run = ui.input().command && ui.take_key(Key::Enter);
        ui.textarea(&mut self.text)
            .multiline(3)
            .max_rows(8)
            .mono()
            .placeholder(EXAMPLES[0].0)
            .aria_label("Query")
            .w_fill();
        ui.flow().w_fill().gap(space::SMALL).children(|ui| {
            let ready = !self.text.trim().is_empty() && !self.result.loading;
            run |= ui
                .button("Run")
                .icon(IconName::Play)
                .primary()
                .tooltip("Ctrl+Enter")
                .disabled(!ready)
                .clicked();
            run &= ready;
            let examples = ui.button("Examples").outline().response();
            ui.dropdown_menu(&examples).children(|ui| {
                for (example, ..) in EXAMPLES {
                    if ui.menu_item(example).clicked() {
                        self.text = example.into();
                    }
                }
            });
            ui.text("Steps that change a playlist can be undone from its “More” menu.").muted().text_sm();
        });
        if run {
            self.run(ui, shared);
        }
        loaded(ui, &self.result, |_, _| {});
        if self.result.is_new() && self.help.is_new() {
            shared.load(ui, &mut self.help, |g| &mut g.query.help, |client| read(client.capabilities()?));
        }
        let Some(Answer { tracks, actions, commands }) = &self.result.value else {
            if !self.result.loading {
                ui.scroll().fill().gap(space::LARGE).children(|ui| {
                    if self.examples(ui) {
                        self.run(ui, shared);
                    }
                    ui.text("Write steps with “|” between them, and whole queries with “;”.")
                        .muted()
                        .w_fill();
                    loaded(ui, &self.help, query_reference);
                });
            }
            return;
        };
        for (i, action) in actions.iter().enumerate() {
            ui.key(i, |ui| drop(ui.text(action).w_fill().selectable()));
        }
        if !commands.is_empty() {
            let height = if tracks.is_some() { size::RESULT_MAX } else { f32::MAX };
            ui.scroll().w_fill().max_h(height).children(|ui| {
                for (i, data) in commands.iter().enumerate() {
                    ui.key(i, |ui| facts(ui, data));
                }
            });
        }
        let Some(tracks) = tracks else { return };
        let chosen: Vec<_> = self.selection.iter().filter_map(|&row| tracks.get(row)).collect();
        let some = !chosen.is_empty();
        let from = if let [track] = chosen[..] { Some(track.file.clone()) } else { None };
        // Songs that are not in the library can be saved, which downloads them, but not played.
        let files = |tracks: &[&Track]| -> Vec<_> {
            tracks.iter().map(|t| t.file.clone()).filter(|file| !file.is_empty()).collect()
        };
        let everything = files(&tracks.iter().collect::<Vec<_>>());
        ui.flow().w_fill().gap(space::SMALL).items_center().children(|ui| {
            let all: Vec<_> = if some { chosen } else { tracks.iter().collect() };
            let files = files(&all);
            let (play, save) = match (some, &from) {
                (_, Some(_)) => ("Play from here", "Save selected as playlist…"),
                (true, None) => ("Play selected", "Save selected as playlist…"),
                (false, None) => ("Play", "Save as playlist…"),
            };
            if ui.button(play).icon(IconName::Play).outline().disabled(files.is_empty()).clicked() {
                if some && from.is_none() {
                    shared.play_found(ui, None, files, None);
                } else {
                    shared.play_found(ui, Some(self.asked.clone()), everything.clone(), from);
                }
            }
            if ui.button(save).icon(IconName::Plus).outline().disabled(all.is_empty()).clicked() {
                shared.save_found(ui, &all.into_iter().cloned().collect::<Vec<_>>());
            }
            let count = count_tracks(tracks.len());
            let count = if some { format!("{} of {count} selected", self.selection.len()) } else { count };
            ui.text(count).muted();
        });
        if tracks.is_empty() {
            return;
        }
        let table = TrackTable {
            tracks,
            numbered: false,
            lyrics: false,
            sortable: false,
            menu_open: false,
            order: None,
            width: 0.0,
        };
        let covers = &mut shared.covers;
        let events = table.show(ui, &mut self.selection, &mut self.cursor, player.current(), |ui, file| {
            // Songs found online have none here.
            if file.is_empty() { Art::None } else { covers.track(ui, file, size::COVER_ROW) }
        });
        if let Some(track) = events.activated.and_then(|row| tracks.get(row))
            && !track.file.is_empty()
        {
            shared.play_found(ui, Some(self.asked.clone()), everything, Some(track.file.clone()));
        }
    }

    /// Returns whether one was chosen that runs at once.
    fn examples(&mut self, ui: &mut Ui<'_>) -> bool {
        let mut run = false;
        ui.column().w_fill().children(|ui| {
            for (query, about, harmless) in EXAMPLES {
                ui.key(query, |ui| {
                    option_row(ui, about, query, |ui| {
                        // What changes or plays something is only written down, to be read first.
                        let name = if harmless { "Run" } else { "Write it" };
                        let button = ui.button(name).outline().small();
                        if button.aria_label(format_args!("{name}: {about}")).clicked() {
                            self.text = query.into();
                            run = harmless;
                        }
                    });
                });
            }
        });
        run
    }

    fn run(&mut self, ui: &Ui<'_>, shared: &mut Shared) {
        self.selection.clear();
        self.cursor = None;
        self.result.value = None;
        let text = self.text.trim().to_owned();
        self.asked.clone_from(&text);
        let request = self.result.begin();
        // A job: a step may download.
        let title = format!("Query: {}", text.lines().next().unwrap_or_default());
        shared.start(ui, title, args!["query", "--", text], move |gui, ui, result| {
            if let Some(player) = result.as_ref().ok().and_then(|e| e.started_player()) {
                gui.shared.own_player(Some(player));
                gui.shared.control(ui, args!["status"]);
            }
            gui.query.result.finish(request, answer(result));
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn programs_show_every_statement() {
        let track = |title| {
            json!({"index": 1, "label": title, "artist": "A", "title": title,
                                   "file": "f.mp3", "duration": 60})
        };
        let data = json!({"statements": [
            {"statement": "a", "exit_code": 0, "data": {"tracks": [track("One")], "actions": [
                {"action": "add", "playlist": "Mix", "added": 1, "failed": []}]}},
            {"statement": "b", "exit_code": 0, "data": {"playlist": "New"}},
            {"statement": "c", "exit_code": 1, "data": null}]});
        let answer: Answer = serde_json::from_value(data).unwrap();
        assert_eq!(answer.tracks.unwrap()[0].title, "One");
        assert_eq!(answer.actions, ["Add · playlist: Mix · added: 1"]);
        assert_eq!(answer.commands, [json!({"playlist": "New"})]);
        let single: Answer = serde_json::from_value(json!({"tracks": [], "actions": []})).unwrap();
        assert!(single.tracks.unwrap().is_empty());
    }
}
