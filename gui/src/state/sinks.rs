//! Players and devices that get copies of the playlists.

use cpui::Ui;
use serde::Deserialize;

use super::job_report::report;
use super::shared::Shared;
use crate::args;

#[derive(Deserialize)]
pub struct Sink {
    pub name: String,
    pub enabled: bool,
    #[serde(default)]
    pub description: String,
}

impl Shared {
    /// Turns the copies for `name` on or off.
    pub fn switch_sink(&mut self, ui: &Ui<'_>, name: &str, on: bool, done: String) {
        let args = args!["config", "set", "--", format!("sinks.{name}.enabled"), on.to_string()];
        self.act_then(ui, args, done, |model, _| model.sinks.reload());
    }

    /// Copies the playlists to players, and names those that did not take them.
    pub fn update_sinks(&mut self, ui: &Ui<'_>, title: String, args: Vec<String>) {
        self.start(ui, title.clone(), args, move |model, ui, mut result| {
            if let Ok(envelope) = &mut result
                && let Some(sinks) = envelope.data["sinks"].as_object()
            {
                let failed: Vec<_> =
                    sinks.iter().filter(|(_, ok)| **ok == false).map(|(name, _)| name.as_str()).collect();
                if !failed.is_empty() {
                    let why = format!("Not updated: {}. Not installed, or not set up.", failed.join(", "));
                    envelope.meta.warnings.push(why);
                    envelope.ok = false;
                }
            }
            report(model, ui, &title, result);
        });
    }
}
