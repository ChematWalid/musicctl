//! A query typed by hand and its result, or the error as the server words it.

use cpui::Ui;
use serde::Deserialize;
use serde_json::{Map, Value};

use super::envelope::read;
use super::library::Track;
use super::loaded::{Loaded, answer};
use super::shared::Shared;
use crate::args;
use crate::text::{scalar, words};

/// The steps and fields of `capabilities`.
#[derive(Deserialize)]
pub struct Language {
    pub stages: Map<String, Value>,
    pub fields: Map<String, Value>,
}

#[derive(Default)]
pub struct Query {
    pub result: Loaded<Answer>,
    /// The query that gave the result.
    pub asked: String,
    pub help: Loaded<Language>,
}

#[derive(Deserialize)]
#[serde(try_from = "Value")]
pub struct Answer {
    /// Of the last statement that has some.
    pub tracks: Option<Vec<Track>>,
    /// What each action did, in one line.
    pub actions: Vec<String>,
    /// What statements that are plain commands returned.
    pub commands: Vec<Value>,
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
    /// Reads what can be typed, until there is a result to show instead.
    pub fn read_help(&mut self, ui: &Ui<'_>, shared: &Shared) {
        if self.result.value.is_none() && !self.result.loading && self.help.is_new() {
            shared.load(ui, &mut self.help, |model| &mut model.query.help, |c| read(c.capabilities()?));
        }
    }

    /// Runs `text`. It is a job, since a step may download.
    pub fn run(&mut self, ui: &Ui<'_>, shared: &mut Shared, text: &str) {
        self.result.value = None;
        let text = text.trim().to_owned();
        self.asked.clone_from(&text);
        let request = self.result.begin();
        let title = format!("Query: {}", text.lines().next().unwrap_or_default());
        shared.start(ui, title, args!["query", "--", text], move |model, ui, result| {
            if let Some(player) = result.as_ref().ok().and_then(|e| e.started_player()) {
                model.shared.own_player(Some(player));
                model.shared.control(ui, args!["status"]);
            }
            model.query.result.finish(request, answer(result));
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
