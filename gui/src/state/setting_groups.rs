//! Where each setting is, as musicctl says it, and finding one by words.

use serde::Deserialize;

use super::model::Model;
use super::options::Options;
use crate::nav::Page;

/// What Settings shows as one page.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Group {
    pub name: String,
    pub sections: Vec<Section>,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Section {
    pub title: String,
    /// Keys of settings, and names of parts.
    pub items: Vec<String>,
}

/// Something among the settings that is no key of the config file.
#[derive(Debug, Default, Deserialize)]
#[serde(default)]
pub struct Part {
    pub name: String,
    pub label: String,
    words: String,
}

/// A setting or part that some words lead to.
#[derive(Debug, PartialEq)]
pub struct Found {
    /// What to show: the one that has to be chosen first where this one is about nothing yet.
    pub item: String,
    pub label: String,
    pub place: String,
}

/// The setting or part that something led to.
pub struct Sought {
    pub item: String,
    /// The page was scrolled there, and the keyboard is there.
    pub is_seen: bool,
}

/// What of Settings is shown.
#[derive(Default)]
pub struct Shown {
    /// The name of the group; empty for the first.
    pub group: String,
    /// The words that are searched.
    pub words: String,
    pub sought: Option<Sought>,
}

impl Section {
    pub fn has(&self, item: &str) -> bool {
        self.items.iter().any(|it| it == item)
    }
}

impl Group {
    pub fn has(&self, item: &str) -> bool {
        self.sections.iter().any(|section| section.has(item))
    }
}

/// Whether each word of `typed` begins one of `known`, as `musicctl config options WORD` finds them.
fn begins(typed: &str, known: &str) -> bool {
    let words = |text: &str| -> Vec<String> {
        let parts = text.split(|letter: char| !letter.is_alphanumeric());
        parts.filter(|word| !word.is_empty()).map(str::to_lowercase).collect()
    };
    let known = words(known);
    words(typed).iter().all(|word| known.iter().any(|it| it.starts_with(word)))
}

impl Options {
    /// The group with `item`.
    pub fn group_with(&self, item: &str) -> Option<&Group> {
        self.groups.iter().find(|group| group.has(item))
    }

    /// What `typed` finds: first where the name has the words, then the others.
    pub fn found(&self, typed: &str) -> Vec<Found> {
        let items = self.groups.iter().flat_map(|group| {
            group
                .sections
                .iter()
                .flat_map(move |section| section.items.iter().map(move |it| (group, section, it)))
        });
        let mut found: Vec<_> = items
            .filter_map(|(group, section, item)| {
                let place = format!("{} › {}", group.name, section.title);
                self.about(item, place).filter(|(words, _)| begins(typed, words)).map(|(_, found)| found)
            })
            .collect();
        found.sort_by_key(|it| !begins(typed, &it.label));
        found
    }

    /// The words of `item`, and what to say of it.
    fn about(&self, item: &str, place: String) -> Option<(&str, Found)> {
        if let Some(part) = self.parts.iter().find(|part| part.name == item) {
            return Some((&part.words, Found { item: item.to_owned(), label: part.label.clone(), place }));
        }
        let setting = self.get(item)?;
        let label = setting.label.clone();
        let first = self.first_needed(setting);
        let place = first.map_or(place.clone(), |first| format!("{place}, only with “{}”", first.label));
        Some((&setting.words, Found { item: first.unwrap_or(setting).key.clone(), label, place }))
    }
}

impl Model {
    /// Opens Settings where `item` is: the key of a setting, or the name of a part.
    pub fn show_setting(&mut self, item: &str) {
        self.page = Page::Settings;
        self.settings.shown.words.clear();
        self.settings.shown.sought = Some(Sought { item: item.to_owned(), is_seen: false });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn options() -> Options {
        serde_json::from_str(include_str!("../app/tests/options.json")).unwrap()
    }

    #[test]
    fn everything_is_in_one_group_and_every_group_has_something() {
        let options = options();
        let mut items: Vec<_> =
            options.groups.iter().flat_map(|it| &it.sections).flat_map(|it| &it.items).collect();
        assert_eq!(items.len(), options.settings.len() + options.parts.len());
        items.sort_unstable();
        items.dedup();
        assert_eq!(items.len(), options.settings.len() + options.parts.len(), "each once");
        assert!(options.groups.iter().flat_map(|it| &it.sections).all(|section| !section.items.is_empty()));
    }

    #[test]
    fn words_that_people_use_lead_to_the_setting() {
        let options = options();
        for (typed, item) in [
            ("dark mode", "gui.brightness"),
            ("colours", "gui.accent"),
            ("folder", "folders"),
            ("Login", "logins"),
            ("scrobble", "counting"),
            ("mp3", "download.format"),
            ("QUALITY", "download.bitrate"),
            ("android", "phone"),
        ] {
            let found = options.found(typed);
            assert!(found.iter().take(6).any(|it| it.item == item), "{typed}: {found:?}");
        }
        assert!(options.found("xqzt").is_empty());
    }

    #[test]
    fn what_is_about_nothing_yet_leads_to_what_it_needs() {
        let found = options().found("address jellyfin");
        let address = found.iter().find(|it| it.label == "Address of Jellyfin").unwrap();
        assert_eq!(address.item, "sinks.jellyfin.enabled");
        assert!(address.place.contains("only with"), "{address:?}");
    }
}
