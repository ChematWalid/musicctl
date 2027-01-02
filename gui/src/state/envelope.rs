//! What `tarab --json` answers.

use serde::Deserialize;
use serde::de::DeserializeOwned;
use serde_json::Value;

use super::preview::Change;
use super::problem::{Action, Problem};

/// What a new user meets, see `tarab/errors.py`.
const NOTHING_YET: &str = "NothingYetError";
/// What was stopped, see `tarab/core/jobs.py`.
const CANCELLED: &str = "JobCancelled";

/// What `tarab --json` answers, see `tarab/ui/output.py`.
#[derive(Clone, Debug, Deserialize)]
pub struct Envelope {
    pub ok: bool,
    #[serde(default)]
    pub data: Value,
    #[serde(default)]
    pub error: Option<Failure>,
    pub meta: Meta,
}

#[derive(Clone, Debug, Deserialize)]
pub struct Failure {
    #[serde(rename = "type")]
    pub kind: String,
    pub message: String,
    /// The same in the words of a program, for who knows them.
    #[serde(default)]
    pub detail: String,
    pub exit_code: i32,
    /// What it leads to.
    #[serde(default)]
    pub action: Action,
    #[serde(default)]
    pub setting: String,
    #[serde(default)]
    pub folder: String,
    #[serde(default)]
    pub line: usize,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Meta {
    pub warnings: Vec<String>,
    /// What the warnings lead to.
    pub actions: Vec<Action>,
    pub dry_run: bool,
    /// A program that is missing. Once it is there, the same command can run again.
    pub needs: String,
    /// What a search looked for instead, as nothing has the given words.
    pub corrected: Option<String>,
    /// What a dry run would change.
    pub would: Option<Vec<Change>>,
}

impl Envelope {
    /// The answer of a command that succeeded, or why it failed with what helps.
    pub fn worked(self) -> Result<Envelope, Problem> {
        if self.ok { Ok(self) } else { Err(self.problem()) }
    }

    /// The data of it.
    pub fn data_or_problem<T: DeserializeOwned>(self) -> Result<T, Problem> {
        Ok(read(self.worked()?.data)?)
    }

    /// The player that the command started.
    ///
    /// The `play` command says it at the top, a pipeline in the report of its stage, a program in that of one
    /// of its statements.
    pub fn started_player(&self) -> Option<&str> {
        fn find(data: &Value) -> Option<&str> {
            let parts = ["actions", "statements"].iter().filter_map(|list| data[list].as_array());
            let mut parts = parts.flatten().rev();
            data["player"]
                .as_str()
                .or_else(|| parts.find_map(|part| find(part).or_else(|| find(&part["data"]))))
        }
        find(&self.data)
    }

    /// Whether the command worked but had nothing to return (exit code 1 without an exception).
    pub fn is_empty_result(&self) -> bool {
        self.data.is_null() && self.error.as_ref().is_some_and(|e| e.exit_code == 1) && self.is_bare()
    }

    /// Only an exit code: the command said what is wrong in its data or warnings.
    pub fn is_bare(&self) -> bool {
        self.error.as_ref().is_some_and(|e| {
            e.kind == "ExitCode" && (e.message.is_empty() || self.meta.warnings.contains(&e.message))
        })
    }

    pub fn was_cancelled(&self) -> bool {
        self.error.as_ref().is_some_and(|error| error.kind == CANCELLED)
    }

    pub fn missing_program(&self) -> Option<String> {
        (!self.ok && !self.meta.needs.is_empty()).then(|| self.meta.needs.clone())
    }

    /// Why the command failed, and what that leads to.
    pub fn problem(&self) -> Problem {
        let text = self.message();
        let Some(Failure { kind, detail, action, setting, folder, line, .. }) = self.error.clone() else {
            return text.into();
        };
        Problem { text, detail, action, setting, folder, line, is_hint: kind == NOTHING_YET }
    }

    /// Why the command failed.
    fn message(&self) -> String {
        match &self.error {
            Some(e) if !e.message.is_empty() && !self.is_bare() => e.message.clone(),
            _ if !self.meta.warnings.is_empty() => self.meta.warnings.join("\n"),
            Some(e) => format!("Tarab failed with exit code {}", e.exit_code),
            None => "Tarab failed".into(),
        }
    }
}

pub fn read<T: DeserializeOwned>(value: Value) -> Result<T, String> {
    serde_json::from_value(value).map_err(|e| format!("Unexpected answer from Tarab: {e}"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    const NOTHING: &str = r#"{"ok": false, "command": "search", "data": null,
        "error": {"type": "ExitCode", "message": "Nothing found.", "exit_code": 1},
        "meta": {"version": "0.1.0", "dry_run": false, "warnings": ["Nothing found."]}}"#;

    fn envelope(text: &str) -> Envelope {
        serde_json::from_str(text).unwrap()
    }

    #[test]
    fn errors_have_a_message() {
        let failed = NOTHING.replace(r#""message": "Nothing found.""#, r#""message": "Library is busy""#);
        assert_eq!(envelope(&failed).data_or_problem::<Value>().unwrap_err().text, "Library is busy");
        assert_eq!(envelope(NOTHING).message(), "Nothing found.");
        let several = NOTHING.replace(r#"["Nothing found."]"#, r#"["One is gone.", "Nothing found."]"#);
        assert_eq!(envelope(&several).message(), "One is gone.\nNothing found.");
    }

    #[test]
    fn only_an_empty_search_is_empty() {
        assert!(envelope(NOTHING).is_empty_result());
        assert!(!envelope(&NOTHING.replace("ExitCode", "TarabError")).is_empty_result());
        let logged = NOTHING.replace(r#""message": "Nothing found.""#, r#""message": "Offline""#);
        assert!(!envelope(&logged).is_empty_result());
    }

    #[test]
    fn players_are_found_in_every_result() {
        let started = |data: Value| {
            let envelope = json!({"ok": true, "data": data, "meta": {"warnings": []}});
            read::<Envelope>(envelope).unwrap().started_player().map(str::to_owned)
        };
        let pipeline =
            json!({"tracks": [], "actions": [{"action": "add"}, {"action": "play", "player": "mpv"}]});
        assert_eq!(started(json!({"player": "mpv"})).as_deref(), Some("mpv"));
        assert_eq!(started(pipeline.clone()).as_deref(), Some("mpv"));
        assert_eq!(
            started(json!({"statements": [{"data": pipeline}, {"data": null}]})).as_deref(),
            Some("mpv")
        );
        assert_eq!(started(Value::Null), None);
    }
}
