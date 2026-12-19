//! Playlists that musicctl fills by rules from its config.

use std::collections::HashMap;

use cpui::{IconName, Ui};
use serde::Deserialize;

use crate::args;
use crate::components::header::header;
use crate::components::loaded::loaded;
use crate::state::jobs::report;
use crate::state::library::Source;
use crate::state::loaded::Loaded;
use crate::state::shared::Shared;
use crate::text::count_tracks;

#[derive(Default)]
pub struct Smart {
    rules: Loaded<Vec<Rule>>,
    preview: Loaded<HashMap<String, Vec<String>>>,
    /// The playlist previewed.
    previewed: String,
}

#[derive(Deserialize)]
struct Rule {
    name: String,
    sort: Option<String>,
    limit: Option<u64>,
}

impl Smart {
    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        header(ui, "Smart playlists", "They fill themselves by your rules, e.g. “played most this month”.");
        if self.rules.is_new() {
            shared.read(ui, &mut self.rules, |g| &mut g.smart.rules, args!["smart", "list"]);
        }
        let empty = self.rules.value.as_ref().is_none_or(Vec::is_empty);
        if !empty && ui.button("Rebuild all").icon(IconName::Refresh).primary().clicked() {
            let text = "Their tracks are replaced by what the rules find now. \
                        Each playlist's “More” menu can undo it.";
            shared.ask(ui, "Rebuild all smart playlists?", text, "Rebuild", |gui, ui| {
                gui.shared.run(ui, "Rebuild smart playlists", args!["smart", "refresh"]);
            });
        }
        let (mut preview, mut rebuild, mut open) = (None, None, None);
        ui.scroll().fill().gap(8).children(|ui| {
            loaded(ui, &self.rules, |ui, rules| {
                if rules.is_empty() {
                    ui.empty("No smart playlists")
                        .icon(IconName::Star)
                        .description("Describe them in the config file, in tables named [smart.\"Name\"].");
                }
                for rule in rules {
                    ui.key(&rule.name, |ui| {
                        ui.card().w_fill().children(|ui| {
                            ui.row().w_fill().gap(8).items_center().children(|ui| {
                                ui.column().w_fill().gap(2).children(|ui| {
                                    ui.text(&rule.name).font_medium().truncate().w_fill();
                                    ui.text(describe(rule)).muted().text_sm();
                                });
                                let button = |ui: &mut Ui<'_>, text: &str| {
                                    let label = format!("{text} {}", rule.name);
                                    ui.button(text).outline().small().aria_label(label).clicked()
                                };
                                if button(ui, "Open") {
                                    open = Some(rule.name.clone());
                                }
                                if button(ui, "Preview") {
                                    preview = Some(rule.name.clone());
                                }
                                if button(ui, "Rebuild") {
                                    rebuild = Some(rule.name.clone());
                                }
                            });
                            if self.previewed == rule.name {
                                loaded(ui, &self.preview, |ui, found| {
                                    let labels = found.values().next().map_or(&[][..], Vec::as_slice);
                                    ui.text(format_args!("{} now", count_tracks(labels.len()))).muted();
                                    for label in labels.iter().take(50) {
                                        ui.text(label).text_sm().truncate().w_fill();
                                    }
                                    if labels.len() > 50 {
                                        ui.text(format_args!("and {} more", labels.len() - 50)).muted();
                                    }
                                });
                            }
                        });
                    });
                }
            });
        });
        if let Some(name) = open {
            if shared.playlist_names().contains(&name) {
                shared.later(ui, |gui, ui| gui.open(ui, Source::Playlist(name)));
            } else {
                shared.error = Some(format!("{name} is not built yet: rebuild it first."));
            }
        }
        if let Some(name) = preview {
            let args = args!["smart", "preview", "--", name.as_str()];
            shared.read_job(ui, format!("Preview {name}"), &mut self.preview, |g| &mut g.smart.preview, args);
            self.previewed = name;
        }
        if let Some(name) = rebuild {
            let args = args!["smart", "refresh", "--", name.as_str()];
            let title = format!("Rebuild {name}");
            shared.start(ui, title.clone(), args, move |gui, ui, result| {
                if result.as_ref().is_ok_and(|e| e.ok) {
                    gui.shared.changed(ui, &name, &title);
                } else {
                    report(gui, ui, &title, result);
                }
            });
        }
    }
}

fn describe(rule: &Rule) -> String {
    let sort = rule.sort.as_deref().filter(|sort| !matches!(*sort, "" | "none"));
    let sort = sort.map(|sort| format!("sorted by {}", sort.replace('_', " ")));
    let limit = rule.limit.filter(|&limit| limit > 0).map(|limit| format!("at most {limit}"));
    let text = [sort, limit].into_iter().flatten().collect::<Vec<_>>().join(", ");
    if text.is_empty() { "all that match".into() } else { text }
}
