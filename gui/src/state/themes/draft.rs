//! A theme that is being made, until it is saved.

use cpui::Ui;
use serde::{Deserialize, Serialize};
use serde_json::Value;

use super::super::client::Client;
use super::super::loaded::answer;
use super::super::model::Model;
use super::super::problem::Problem;
use super::{Listing, Theme};
use crate::args;
use crate::look::{Brightness, Look, OF_THEME, Side, Unreadable, Values};

/// The field that says which sides a theme has.
const SIDES: &str = "sides";

/// It is kept with the state of the window, so that it is there after a restart too.
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Draft {
    /// The theme that it began as.
    pub base: String,
    /// That is the theme to change. Else a new one is made.
    pub own: bool,
    /// What the file of that was then.
    pub stamp: String,
    /// The name as it is typed.
    pub name: String,
    pub values: Values,
    /// Those of `base`.
    pub start: Values,
    /// Its colours are drawn as they are, also where they are hard to see.
    pub keep: bool,
    /// That was so at the start.
    pub kept: bool,
    /// Where each field can go back to: the theme that this was copied from.
    pub origin: Values,
    /// The name of a new one at the start.
    pub named: String,
    /// The fields that were changed and what they had, for Undo.
    #[serde(skip)]
    past: Vec<(String, Value)>,
    /// The field that the pointer drags.
    #[serde(skip)]
    dragged: Option<String>,
}

/// What musicctl says about a draft.
#[derive(Default)]
pub struct Checked {
    /// The command that asked, and the one that was answered.
    asked: Vec<String>,
    answered: Vec<String>,
    waits: bool,
    /// In its own colours.
    pub unreadable: Vec<Unreadable>,
    pub corrected: Values,
    /// The name as a file can have it.
    pub name: String,
    /// Whether another theme has that name.
    pub taken: bool,
    /// Why the last question has no answer. The rest is from the one before.
    pub problem: Option<Problem>,
}

#[derive(Default, serde::Deserialize)]
#[serde(default)]
struct Answer {
    theme: Theme,
    name: String,
    free: bool,
}

impl Draft {
    /// A copy of `theme`, or with `own` a change of it.
    pub fn of(theme: &Theme, list: &Listing, own: bool) -> Draft {
        let origin = if own { list.get(&theme.copied_from).or(list.get(&list.present)) } else { Some(theme) };
        let name = if own { theme.name.clone() } else { free_name(&theme.name, list) };
        Draft {
            base: theme.name.clone(),
            own,
            stamp: theme.stamp.clone(),
            named: name.clone(),
            name,
            keep: theme.keeps,
            kept: theme.keeps,
            values: theme.values.clone(),
            start: theme.values.clone(),
            origin: origin.unwrap_or(theme).values.clone(),
            ..Draft::default()
        }
    }

    /// Goes on as a new theme, which begins as it is now.
    pub fn become_new(&mut self, list: &Listing) {
        (self.own, self.name) = (false, free_name(&self.base, list));
        self.named.clone_from(&self.name);
    }

    /// The theme that it began as is gone, renamed or deleted: goes on as a new one that begins as the usual look, so
    /// that nothing of it is lost.
    fn outlive_base(&mut self, list: &Listing) {
        let Some(present) = list.get(&list.present).filter(|_| list.get(&self.base).is_none()) else {
            return;
        };
        (self.own, self.base, self.start) = (false, present.name.clone(), present.values.clone());
        self.named.clear();
    }

    /// Goes on after `sent` was saved as the theme `name`, whose file has this `stamp` now.
    pub(super) fn follow_saved(&mut self, sent: Draft, name: &str, stamp: &str) {
        self.own = self.name == sent.name;
        if self.own {
            name.clone_into(&mut self.name);
        }
        (self.base, self.named, self.stamp) = (name.to_owned(), name.to_owned(), stamp.to_owned());
        (self.start, self.kept) = (sent.values, sent.keep);
    }

    /// Whether `other` would be saved as the same.
    pub(super) fn is_like(&self, other: &Draft) -> bool {
        (&self.name, &self.values, self.keep) == (&other.name, &other.values, other.keep)
    }

    /// Gives the field `key` another value. All that comes while it is `dragged` is one step for Undo.
    pub fn set(&mut self, key: String, value: Value, dragged: bool) {
        let was = self.values.insert(key.clone(), value).unwrap_or_default();
        if self.dragged.as_ref() != Some(&key) {
            self.past.push((key.clone(), was));
        }
        self.dragged = dragged.then_some(key);
    }

    /// Makes the field that was changed last what it was.
    pub fn undo(&mut self) {
        self.dragged = None;
        if let Some((key, was)) = self.past.pop() {
            self.values.insert(key, was);
        }
    }

    /// The side that it has, if that is only one.
    pub fn only_side(&self) -> Option<Side> {
        Side::BOTH.into_iter().find(|side| self.values.get(SIDES).is_some_and(|it| it == side.name()))
    }

    /// Makes it a theme for light and dark.
    pub fn have_both_sides(&mut self) {
        self.set(SIDES.into(), "both".into(), false);
    }

    /// The accent of the theme is another one than at the start.
    pub fn has_new_accent(&self) -> bool {
        Side::BOTH
            .map(|side| format!("{}.accent", side.name()))
            .iter()
            .any(|key| self.values.get(key) != self.start.get(key))
    }

    /// How the GUI looks in it on `side`, with these colours `corrected`. The `accent` that the user has for all themes
    /// gives way to a new one.
    pub fn look(&self, side: Option<Side>, accent: &str, corrected: Option<&Values>) -> Look {
        let brightness = match side {
            Some(Side::Light) => Brightness::Light,
            Some(Side::Dark) => Brightness::Dark,
            None => Brightness::Desktop,
        };
        let accent = if self.has_new_accent() { OF_THEME } else { accent };
        let mut values = self.values.clone();
        values.extend(corrected.filter(|_| !self.keep).cloned().unwrap_or_default());
        Look { theme: self.name.clone(), values, brightness, accent: accent.into(), ..Look::default() }
    }

    pub fn is_changed(&self) -> bool {
        self.values != self.start || self.keep != self.kept || (!self.own && self.name != self.named)
    }

    /// What to ask musicctl about it.
    fn question(&self) -> Vec<String> {
        let name = Some(format!("--name={}", self.name)).filter(|_| !self.name.trim().is_empty());
        [args!["theme", "check"], self.options(), name.into_iter().collect(), args!["--", self.base.as_str()]]
            .concat()
    }

    /// `--set` for each field that is another one than at the start.
    pub fn options(&self) -> Vec<String> {
        let changed = self.values.iter().filter(|(key, value)| self.start.get(*key) != Some(value));
        changed.map(|(key, value)| format!("--set={key}={}", plain(value))).collect()
    }
}

impl Checked {
    /// What is drawn instead of some colours of `draft`. While something is dragged, or as long as musicctl has not
    /// looked at it, the colours are those that the user chooses.
    pub fn of(&self, draft: &Draft, dragging: bool) -> Option<&Values> {
        (!dragging && self.answered == draft.question()).then_some(&self.corrected)
    }
}

fn plain(value: &Value) -> String {
    value.as_str().map_or_else(|| value.to_string(), str::to_owned)
}

/// `name` with the first number that makes it a new one.
fn free_name(name: &str, list: &Listing) -> String {
    let taken = |name: &str| list.themes.iter().any(|it| it.name.to_lowercase() == name.to_lowercase());
    let mut names = (2..).map(|number| format!("{name} {number}"));
    names.find(|name| !taken(name)).unwrap_or_default()
}

impl Model {
    /// Asks what is hard to read in the draft, and whether its name is free. One question at a time, so that nothing
    /// piles up while somebody drags in the colour picker.
    pub(super) fn check_draft(&mut self, ui: &mut Ui<'_>) {
        let Some(draft) = self.window.state.theme_draft.as_mut().filter(|_| self.themes.editing) else {
            return;
        };
        if !ui.input().down {
            draft.dragged = None;
        }
        let list = &self.themes.list;
        if let Some(list) = list.value.as_ref().filter(|_| !list.is_new() && !list.loading) {
            draft.outlive_base(list);
        }
        let args = draft.question();
        let checked = &mut self.themes.checked;
        if checked.waits || checked.asked == args {
            return;
        }
        (checked.waits, checked.asked) = (true, args.clone());
        let ask = move |client: &dyn Client| client.command(&args);
        self.shared.call(ui, ask, |model, ui, result| {
            let checked = &mut model.themes.checked;
            checked.waits = false;
            let found = answer::<Answer>(result);
            checked.problem = found.error;
            if let Some(answer) = found.value {
                checked.answered.clone_from(&checked.asked);
                (checked.unreadable, checked.corrected) = (answer.theme.unreadable, answer.theme.corrected);
                (checked.taken, checked.name) = (!answer.name.is_empty() && !answer.free, answer.name);
            }
            ui.request_repaint();
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn list() -> Listing {
        let list: Value = serde_json::from_str(crate::app::tests::THEMES).unwrap();
        serde_json::from_value(list).unwrap()
    }

    #[test]
    fn only_what_was_changed_is_sent() {
        let list = list();
        let mut draft = Draft::of(list.get("Black").unwrap(), &list, false);
        assert_eq!((draft.name.as_str(), draft.is_changed()), ("Black 2", false));
        draft.values.insert("corners".into(), 3.into());
        draft.values.insert("dark.text".into(), "#ffffff".into());
        assert_eq!(draft.options(), ["--set=corners=3", "--set=dark.text=#ffffff"]);
    }

    #[test]
    fn a_field_goes_back_to_the_theme_that_it_was_copied_from() {
        let mut list = list();
        let mine = Theme { name: "Mine".into(), own: true, copied_from: "Paper".into(), ..Theme::default() };
        list.themes.push(mine.clone());
        assert_eq!(Draft::of(&mine, &list, true).origin, list.get("Paper").unwrap().values);
        let gone = Theme { copied_from: "Gone".into(), ..mine };
        assert_eq!(Draft::of(&gone, &list, true).origin, list.get("musicctl").unwrap().values);
    }
}
