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

fn words(text: &str) -> Vec<String> {
    let text = text.replace('-', "");
    let parts = text.split(|letter: char| !letter.is_alphanumeric());
    parts.filter(|word| !word.is_empty()).map(str::to_lowercase).collect()
}

/// In a shorter word one other letter makes another word.
const SHORTEST: usize = 5;

/// Whether `typed` begins `known` but for one letter that is wrong, missing or too many.
fn one_off(typed: &str, known: &str) -> bool {
    let (typed, known): (Vec<_>, Vec<_>) = (typed.chars().collect(), known.chars().collect());
    if known.len() < SHORTEST || typed.len() < SHORTEST - 1 {
        return false;
    }
    let same = typed.iter().zip(&known).take_while(|(a, b)| a == b).count();
    let (typed, known) = (&typed[same..], &known[same..]);
    let (typed_on, known_on) = (typed.get(1..).unwrap_or_default(), known.get(1..).unwrap_or_default());
    let (wrong, missing) = (known_on.starts_with(typed_on), known_on.starts_with(typed));
    wrong || missing || known.starts_with(typed_on)
}

/// Whether there are words in `typed`, and each begins one of `known`, as `musicctl config options WORD` finds them.
/// If `near`, one letter may be wrong.
fn begins(typed: &str, known: &str, near: bool) -> bool {
    let (typed, known) = (words(typed), words(known));
    let fits = |word: &String| known.iter().any(|it| it.starts_with(word) || (near && one_off(word, it)));
    !typed.is_empty() && typed.iter().all(fits)
}

impl Options {
    /// The group with `item`.
    pub fn group_with(&self, item: &str) -> Option<&Group> {
        self.groups.iter().find(|group| group.has(item))
    }

    /// What people read as the name of `item`.
    pub fn label(&self, item: &str) -> Option<&str> {
        let part = || self.parts.iter().find(|part| part.name == item).map(|part| &*part.label);
        self.get(item).map(|setting| &*setting.label).or_else(part)
    }

    /// What `typed` finds. One wrong letter in a word is forgiven when nothing has the words as they are.
    pub fn found(&self, typed: &str) -> Vec<Found> {
        let found = self.found_with(typed, false);
        if found.is_empty() { self.found_with(typed, true) } else { found }
    }

    /// First where the name has the words, then the others.
    fn found_with(&self, typed: &str, near: bool) -> Vec<Found> {
        let items = self.groups.iter().flat_map(|group| {
            group
                .sections
                .iter()
                .flat_map(move |section| section.items.iter().map(move |it| (group, section, it)))
        });
        let mut found: Vec<_> = items
            .filter_map(|(group, section, item)| {
                let place = format!("{} › {}", group.name, section.title);
                self.about(item, place)
                    .filter(|(words, _)| begins(typed, words, near))
                    .map(|(_, found)| found)
            })
            .collect();
        found.sort_by_key(|it| !begins(typed, &it.label, near));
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
    use std::collections::HashMap;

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

    /// The examples that `musicctl config options WORD` is tested with too.
    #[derive(Deserialize)]
    struct Search {
        rule: Vec<(String, String, String)>,
        leads: Vec<(String, String)>,
        first: HashMap<String, String>,
        only: HashMap<String, Vec<String>>,
        nothing: Vec<String>,
    }

    fn search() -> Search {
        serde_json::from_str(include_str!("../../../tests/golden/setting_search.json")).unwrap()
    }

    #[test]
    fn words_fit_when_they_begin_so_or_have_one_wrong_letter() {
        for (typed, known, fit) in search().rule {
            let is = (begins(&typed, &known, false), begins(&typed, &known, true));
            assert_eq!(is, (fit == "exact", fit != "no"), "{typed}, {known}");
        }
    }

    #[test]
    fn words_that_people_use_lead_to_the_setting() {
        let (options, search) = (options(), search());
        let items = |typed: &str| -> Vec<_> { options.found(typed).into_iter().map(|it| it.item).collect() };
        for (typed, item) in &search.leads {
            assert!(items(typed).iter().take(6).any(|it| it == item), "{typed}: {:?}", items(typed));
        }
        for (typed, item) in &search.first {
            assert_eq!(&items(typed)[0], item, "{typed}");
        }
        for (typed, only) in &search.only {
            assert_eq!(&items(typed), only, "{typed}");
        }
        for typed in &search.nothing {
            assert!(items(typed).is_empty(), "{typed}");
        }
    }

    #[test]
    fn what_is_about_nothing_yet_leads_to_what_it_needs() {
        let found = options().found("address jellyfin");
        let address = found.iter().find(|it| it.label == "Address of Jellyfin").unwrap();
        assert_eq!(address.item, "sinks.jellyfin.enabled");
        assert!(address.place.contains("only with"), "{address:?}");
    }
}
