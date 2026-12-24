//! Slots for what is read from musicctl: empty, loading, read, or why it failed.

use serde::de::DeserializeOwned;

use super::envelope::{Envelope, read};
use super::problem::{Action, Problem};
use super::remedy::remedy;

/// Something read from musicctl.
pub struct Loaded<T> {
    pub value: Option<T>,
    pub error: Option<Problem>,
    pub warnings: Vec<String>,
    /// What the warnings lead to.
    pub actions: Vec<Action>,
    pub loading: bool,
    /// Number of the latest request; answers to earlier ones are dropped.
    request: u64,
    outdated: bool,
}

impl<T> Default for Loaded<T> {
    fn default() -> Self {
        Loaded {
            value: None,
            error: None,
            warnings: Vec::new(),
            actions: Vec::new(),
            loading: false,
            request: 0,
            outdated: false,
        }
    }
}

impl<T> Loaded<T> {
    /// Whether it is to be read: for the first time, or [again](Self::reload).
    pub fn is_new(&self) -> bool {
        self.request == 0 || self.outdated
    }

    pub fn begin(&mut self) -> u64 {
        self.request += 1;
        self.loading = true;
        self.outdated = false;
        self.request
    }

    /// Takes the answer to `request`, unless a later one was made.
    pub fn finish(&mut self, request: u64, answer: Answer<T>) {
        if self.is_latest(request) {
            let Answer { value, error, warnings, actions } = answer;
            *self =
                Loaded { value, error, warnings, actions, loading: false, request, outdated: self.outdated };
        }
    }

    pub fn is_latest(&self, request: u64) -> bool {
        request == self.request
    }

    /// Has it read again, and keeps showing the old value until then.
    pub fn reload(&mut self) {
        self.outdated = true;
    }

    /// Empties it and drops an answer that is still to come.
    pub fn clear(&mut self) {
        *self = Loaded { request: self.request + 1, ..Loaded::default() };
    }
}

/// What a command returned: after a partial failure, data and an error.
pub struct Answer<T> {
    pub value: Option<T>,
    pub error: Option<Problem>,
    pub warnings: Vec<String>,
    /// What the warnings lead to, without what the error has a button for.
    pub actions: Vec<Action>,
}

impl<T, E: Into<Problem>> From<Result<T, E>> for Answer<T> {
    fn from(result: Result<T, E>) -> Self {
        let (value, error) = match result {
            Ok(value) => (Some(value), None),
            Err(error) => (None, Some(error.into())),
        };
        Answer { value, error, warnings: Vec::new(), actions: Vec::new() }
    }
}

/// With data, a bare exit code says only that some of it is bad news.
pub fn answer<T: DeserializeOwned>(result: Result<Envelope, String>) -> Answer<T> {
    let envelope = match result {
        Ok(envelope) => envelope,
        Err(error) => return Err(error).into(),
    };
    let nothing = envelope.data.is_null();
    let error = match &envelope.error {
        Some(_) if nothing || !envelope.is_bare() => Some(envelope.problem()),
        _ => None,
    };
    let warnings = if nothing && error.is_some() { Vec::new() } else { envelope.meta.warnings };
    let mut actions = envelope.meta.actions;
    if let Some(offered) = error.as_ref().and_then(|error| remedy(error.action)) {
        actions.retain(|action| remedy(*action) != Some(offered));
    }
    match read(envelope.data) {
        _ if nothing && error.is_some() => Answer { value: None, error, warnings, actions },
        Ok(value) => Answer { value: Some(value), error, warnings, actions },
        Err(unreadable) => {
            Answer { value: None, error: error.or(Some(unreadable.into())), warnings, actions }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn late_answers_are_dropped() {
        let mut slot = Loaded::default();
        let (first, second) = (slot.begin(), slot.begin());
        slot.finish(first, Ok::<_, Problem>(1).into());
        assert!(slot.loading && slot.value.is_none());
        slot.finish(second, Ok::<_, Problem>(2).into());
        assert_eq!(slot.value, Some(2));
        let third = slot.begin();
        slot.reload();
        slot.finish(third, Ok::<_, Problem>(3).into());
        assert!(slot.is_new(), "it changed while it was read");
        slot.clear();
        slot.finish(second, Ok::<_, Problem>(3).into());
        assert_eq!(slot.value, None);
    }

    #[test]
    fn partial_failures_keep_their_data() {
        let envelope = |data: &str, kind: &str, message: &str| {
            let text = format!(
                r#"{{"ok": false, "data": {data}, "error": {{"type": "{kind}", "message": "{message}",
                "exit_code": 1}}, "meta": {{"warnings": ["w"]}}}}"#
            );
            answer::<Vec<u8>>(Ok(serde_json::from_str(&text).unwrap()))
        };
        let findings = envelope("[1]", "ExitCode", "w");
        assert_eq!((findings.value, findings.error), (Some(vec![1]), None));
        assert_eq!(findings.warnings, ["w"]);
        let partial = envelope("[1]", "SyncError", "half");
        assert_eq!((partial.value, partial.error), (Some(vec![1]), Some("half".into())));
        let failed = envelope("null", "ExitCode", "w");
        assert_eq!((failed.value, failed.error), (None, Some("w".into())));
        assert!(failed.warnings.is_empty(), "shown once");
    }

    #[test]
    fn what_the_error_leads_to_is_offered_once() {
        let text = r#"{"ok": false, "data": null, "error": {"type": "MusicctlError", "message": "No song.",
            "exit_code": 1, "action": "add_songs"},
            "meta": {"warnings": ["No song."], "actions": ["add_songs", "install_programs"]}}"#;
        let failed = answer::<Vec<u8>>(Ok(serde_json::from_str(text).unwrap()));
        assert_eq!(failed.error.unwrap().action, Action::AddSongs);
        assert_eq!(failed.actions, [Action::InstallPrograms]);
    }
}
