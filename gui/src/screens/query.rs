//! Pipelines typed by hand, with their result or the error as the server words it.

use std::collections::BTreeSet;

use cpui::{Align, IconName, Key, TableColumn, Ui};
use serde::Deserialize;
use serde_json::{Map, Value};

use crate::args;
use crate::components::facts::facts;
use crate::components::loaded::loaded;
use crate::state::library::Track;
use crate::state::loaded::{Loaded, answer};
use crate::state::shared::Shared;
use crate::text::{clock, count_tracks};
use crate::text::{scalar, words};

const EXAMPLES: [&str; 4] = [
    "from library where genre:rap AND plays>3 sort by plays limit 20",
    "from library where plays:0 | add \"Never played\"",
    "search love | play --background",
    "playlist create Mix; from library where year>=2020 limit 20 | add Mix",
];

#[derive(Default)]
pub struct Query {
    text: String,
    result: Loaded<Answer>,
    help: Loaded<Help>,
    selection: BTreeSet<usize>,
}

/// What can be typed, with what it does.
#[derive(Deserialize)]
struct Help {
    stages: Map<String, Value>,
    fields: Map<String, Value>,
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

fn reference(ui: &mut Ui<'_>, entries: &Map<String, Value>) {
    ui.description_list().children(|list| {
        for (name, about) in entries {
            list.key(name, |list| list.item(name).text(about.as_str().unwrap_or_default()));
        }
    });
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
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        crate::components::header::header(
            ui,
            "Query",
            "Pick tracks and do something with them: steps separated by “|”, whole queries by “;”.",
        );
        // Before the text box, which would take Enter for a new line.
        let mut run = ui.input().command && ui.take_key(Key::Enter);
        ui.textarea(&mut self.text)
            .multiline(3)
            .max_rows(8)
            .mono()
            .placeholder(EXAMPLES[0])
            .aria_label("Query")
            .w_fill();
        ui.flow().w_fill().gap(8).children(|ui| {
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
                for example in EXAMPLES {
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
            shared.read(ui, &mut self.help, |g| &mut g.query.help, args!["query"]);
        }
        let Some(Answer { tracks, actions, commands }) = &self.result.value else {
            if !self.result.loading {
                ui.scroll().fill().gap(16).children(|ui| {
                    loaded(ui, &self.help, |ui, help| {
                        for (title, entries) in [("Steps", &help.stages), ("Fields", &help.fields)] {
                            ui.heading(title);
                            ui.key(title, |ui| reference(ui, entries));
                        }
                    });
                });
            }
            return;
        };
        for (i, action) in actions.iter().enumerate() {
            ui.key(i, |ui| drop(ui.text(action).w_fill().selectable()));
        }
        if !commands.is_empty() {
            ui.scroll().w_fill().max_h(if tracks.is_some() { 120.0 } else { f32::MAX }).children(|ui| {
                for (i, data) in commands.iter().enumerate() {
                    ui.key(i, |ui| facts(ui, data));
                }
            });
        }
        let Some(tracks) = tracks else { return };
        ui.text(count_tracks(tracks.len())).muted();
        if tracks.is_empty() {
            return;
        }
        let columns = [
            TableColumn::new("Title").w_fill(),
            TableColumn::new("Artist").w_fill(),
            TableColumn::new("Length").w(80).align(Align::End),
        ];
        ui.table(&columns, tracks.len()).selection(&mut self.selection).h_fill().show(|row, i| {
            row.text(&tracks[i].title).truncate();
            row.text(&tracks[i].artist).truncate();
            row.text(clock(f64::from(tracks[i].duration))).muted();
        });
    }

    fn run(&mut self, ui: &Ui<'_>, shared: &mut Shared) {
        self.selection.clear();
        let text = self.text.trim().to_owned();
        let request = self.result.begin();
        // A job: a step may download.
        let title = format!("Query: {}", text.lines().next().unwrap_or_default());
        shared.start(ui, title, args!["query", "--", text], move |gui, ui, result| {
            if let Some(player) = result.as_ref().ok().and_then(|e| e.started_player()) {
                gui.shared.own_player(player);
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
