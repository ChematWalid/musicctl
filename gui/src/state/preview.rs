//! What a command would change, asked before it runs.

use cpui::Ui;
use serde::Deserialize;

use super::envelope::Envelope;
use super::loaded::{Answer, Loaded};
use super::shared::Shared;
use crate::args;

/// One kind of change, see `musicctl/ui/planned.py`.
#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct Change {
    /// Follows the word "would".
    pub what: String,
    /// What it is about, by name.
    pub items: Vec<String>,
    /// Something would be gone afterwards.
    pub deletes: bool,
}

/// The last one that was asked for. It tells nothing about a command with other arguments.
#[derive(Default)]
pub struct Preview {
    args: Vec<String>,
    changes: Loaded<Vec<Change>>,
}

impl Preview {
    /// What `args` would change, if that was asked.
    pub fn of(&self, args: &[String]) -> Option<&Loaded<Vec<Change>>> {
        (!self.args.is_empty() && self.args == args).then_some(&self.changes)
    }

    /// Something was changed: what was found may be wrong now.
    pub fn outdated(&mut self) {
        if !self.changes.loading {
            self.args.clear();
        }
    }
}

impl Shared {
    /// Asks what `args`, the command of the button `name`, would change.
    pub fn preview(&mut self, ui: &Ui<'_>, name: &str, args: Vec<String>) {
        self.preview.changes.clear();
        let request = self.preview.changes.begin();
        let dry = [args!["--dry-run"], args.clone()].concat();
        self.preview.args = args;
        self.start(ui, format!("Preview: {name}"), dry, move |model, _, result| {
            model.shared.preview.changes.finish(request, changes(result));
        });
    }
}

fn changes(result: Result<Envelope, String>) -> Answer<Vec<Change>> {
    let envelope = match result {
        Ok(envelope) => envelope,
        Err(error) => return Err(error).into(),
    };
    let message = envelope.message();
    // One that found problems may still say what it would do about them.
    match envelope.meta.would {
        Some(changes) => {
            let (warnings, actions) = (envelope.meta.warnings, envelope.meta.actions);
            Answer { value: Some(changes), error: None, warnings, actions }
        }
        None if envelope.ok => Err("This musicctl does not say what it would change.".to_owned()).into(),
        None => Err(message).into(),
    }
}
