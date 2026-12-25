//! The themes, which one is on, and the one that is being made.

mod calls;
mod draft;

use cpui::Ui;
use serde::Deserialize;

pub use self::calls::is_theme;
pub use self::draft::{Checked, Draft};
use super::activity::Entry;
use super::loaded::{Loaded, answer};
use super::model::Model;
use crate::args;
use crate::look::{Look, Side, Values};

/// The answer of `musicctl theme list`.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Listing {
    pub look: Look,
    /// The name of the present look.
    pub present: String,
    /// Where the files of the user are.
    pub folder: String,
    pub fields: Vec<Field>,
    pub themes: Vec<Theme>,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Theme {
    pub name: String,
    pub about: String,
    /// It belongs to the user, who can change it.
    pub own: bool,
    pub copied_from: String,
    /// Another one after every change of the file.
    pub stamp: String,
    /// Why it cannot be used.
    pub problem: String,
    pub values: Values,
    pub unreadable: Vec<Unreadable>,
    /// What to change so that all of it can be read.
    pub corrected: Values,
}

/// Two colours that are too alike.
#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct Unreadable {
    pub side: String,
    /// The field of the text.
    pub key: String,
    /// `Quiet text on the sidebar and the player bar`
    pub words: String,
    /// That of the text, and that behind it.
    pub colours: (String, String),
}

/// A thing that a theme can change, by the table of musicctl.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Field {
    pub name: String,
    pub kind: FieldKind,
    pub group: String,
    pub label: String,
    pub help: String,
    pub min: i64,
    pub max: i64,
    /// Rarely needed.
    pub more: bool,
    /// Where it is among the [`Values`]: once, or for each side.
    pub keys: Vec<String>,
    pub choices: Vec<Choice>,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum FieldKind {
    Colour,
    Accent,
    Number,
    Choice,
    /// One that this GUI does not know yet.
    #[default]
    #[serde(other)]
    Unknown,
}

#[derive(Clone, Debug, Default, Deserialize)]
pub struct Choice {
    pub value: String,
    pub label: String,
}

impl Field {
    /// The key on `side`.
    pub fn key(&self, side: Side) -> Option<&str> {
        let of_side = |key: &&String| key.starts_with(side.name()) || !key.contains('.');
        self.keys.iter().find(of_side).map(String::as_str)
    }
}

impl Listing {
    pub fn get(&self, name: &str) -> Option<&Theme> {
        self.themes.iter().find(|theme| theme.name == name)
    }
}

#[derive(Default)]
pub struct Themes {
    pub list: Loaded<Listing>,
    /// The draft that the window remembers is worn.
    pub editing: bool,
    /// The side of it that is worn; `None` for that of the desktop.
    pub side: Option<Side>,
    pub checked: Checked,
    /// The accent for every theme was chosen, and is saved when the pointer lets go.
    pub accent_waits: bool,
}

impl Themes {
    /// `entry` ended: it may have changed a theme, or which one is on.
    pub fn outdated(&mut self, entry: &Entry) {
        if ["theme", "--theme", "config", "restore"].iter().any(|word| entry.has(word)) {
            self.list.reload();
        }
    }
}

impl Model {
    /// Reads the themes when they may be others, and puts on what is to be worn. For the start of every frame.
    pub fn follow_themes(&mut self, ui: &mut Ui<'_>) {
        if self.themes.list.is_new() && !self.themes.list.loading {
            let request = self.themes.list.begin();
            let read = |client: &dyn super::client::Client| client.command(&args!["theme", "list"]);
            self.shared.call(ui, read, move |model, _, result| model.take_themes(request, answer(result)));
        }
        self.check_draft(ui);
        let draft = self.window.state.theme_draft.as_ref().filter(|_| self.themes.editing);
        let worn = draft.map(|draft| draft.look(self.themes.side, &self.window.state.look.accent));
        let worn = worn.as_ref().unwrap_or(&self.window.state.look);
        if self.shared.look != *worn {
            self.shared.look = worn.clone();
        }
    }

    /// While a change is on its way, the answer may be how it was before.
    fn take_themes(&mut self, request: u64, answer: super::loaded::Answer<Listing>) {
        if !self.themes.list.is_latest(request) {
            return;
        }
        self.themes.list.finish(request, answer);
        if self.shared.editing || self.themes.accent_waits {
            self.themes.list.reload();
        } else if let Some(list) = &self.themes.list.value {
            self.window.state.look = list.look.clone();
        }
    }

    /// What is hard to read in what is worn, unless the user knows that already.
    pub fn unreadable(&self) -> &[Unreadable] {
        let known = |pairs: &[Unreadable]| noted(pairs) == self.window.state.readable_enough;
        let list = self.themes.list.value.as_ref();
        let found = match self.themes.editing {
            true => &self.themes.checked.unreadable[..],
            false => list
                .and_then(|list| list.get(&self.window.state.look.theme))
                .map_or(&[][..], |t| &t.unreadable),
        };
        if known(found) { &[] } else { found }
    }

    /// The warning about these colours does not come back.
    pub fn leave_unreadable(&mut self) {
        self.window.state.readable_enough = noted(self.unreadable());
    }
}

/// What the window remembers of `pairs`: another colour is another text.
fn noted(pairs: &[Unreadable]) -> String {
    pairs
        .iter()
        .map(|it| format!("{} {} {}", it.key, it.colours.0, it.colours.1))
        .collect::<Vec<_>>()
        .join(", ")
}
