//! The themes, which one is on, and the one that is being made.

mod arriving;
mod calls;
mod draft;
mod filter;

use std::sync::OnceLock;

use cpui::{Color, Ui};
use serde::Deserialize;

use self::arriving::Arriving;
pub use self::calls::is_theme;
pub use self::draft::{Checked, Draft};
pub use self::filter::{Filter, Kind};
use super::activity::Entry;
use super::fonts::Samples;
use super::loaded::{Loaded, answer};
use super::message::message;
use super::model::Model;
use crate::args;
use crate::fonts::Fonts;
use crate::look::{Correction, Look, Side, Unreadable, Values};
use crate::nav::Command;
use crate::theme::{self, Tint};

/// The answer of `tarab theme list`.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Listing {
    pub look: Look,
    pub fonts: Fonts,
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
    /// What it has in common with others, such as `Catppuccin`.
    pub family: String,
    /// Where its colours are from; empty for those of Tarab and of the user.
    pub source: String,
    pub licence: String,
    /// `light`, `dark`, `pink` and so on.
    pub tags: Vec<String>,
    /// What is hard to read in its own colours.
    pub unreadable: Vec<Unreadable>,
    /// The colours that are drawn instead of some of its own.
    pub corrected: Values,
    /// The user wants its own colours all the same.
    pub keeps: bool,
    #[serde(skip)]
    drawn: OnceLock<[Drawn; 2]>,
}

/// The colours of the picture of a theme, and that of its sidebar.
type Drawn = (cpui::Theme, Color);

impl Theme {
    /// What it stands with in the list.
    pub fn family_name(&self) -> &str {
        if self.family.is_empty() { &self.name } else { &self.family }
    }

    /// Its values as they are drawn.
    pub fn worn(&self) -> Values {
        let mut values = self.values.clone();
        if !self.keeps {
            values.extend(self.corrected.clone());
        }
        values
    }

    /// What its picture is drawn with on `side`, if it has that. Made once, as it takes long for many themes.
    pub fn drawn(&self, side: Side) -> Drawn {
        let make = || {
            let look = Look { values: self.worn(), ..Look::default() };
            Side::BOTH.map(|side| {
                let theme = theme::themed(&look, look.worn(side), Tint::default());
                (theme, theme::shelf(&look, &theme))
            })
        };
        self.drawn.get_or_init(make)[usize::from(side == Side::BOTH[1])]
    }

    /// Whose colours these are, for those of other projects.
    pub fn credit(&self) -> String {
        if self.source.is_empty() {
            String::new()
        } else {
            format!("Colours: {} ({}).", self.source, self.licence)
        }
    }
}

/// A thing that a theme can change, by the table of Tarab.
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

#[derive(Clone, Debug, PartialEq)]
pub enum Focus {
    /// The first thing that can be changed in the editor.
    Editor,
    /// The card of this theme.
    Card(String),
}

#[derive(Default)]
pub struct Themes {
    pub filter: Filter,
    pub list: Loaded<Listing>,
    /// The draft that the window remembers is worn.
    pub editing: bool,
    /// The side of it that is worn; `None` for that of the desktop.
    pub side: Option<Side>,
    pub checked: Checked,
    /// What gets the keyboard when it is drawn.
    pub focus: Option<Focus>,
    /// The accent for every theme was chosen, and is saved when the pointer lets go.
    pub accent_waits: bool,
    /// The usual look is worn, and Tarab hears of it when the change of now has ended.
    usual_waits: bool,
    arriving: Arriving,
    pub samples: Samples,
    /// Whether the user wants to see the choice of fonts; `None` for only when one has a problem.
    pub fonts_open: Option<bool>,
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
    /// Reads the themes when they may be others and nothing is being changed, and puts on what is to be worn. For the
    /// start of every frame.
    pub fn follow_themes(&mut self, ui: &mut Ui<'_>) {
        if self.themes.usual_waits {
            self.use_present_look(ui);
        }
        let changes = self.shared.editing || self.themes.accent_waits;
        if self.themes.list.is_new() && !self.themes.list.loading && !changes {
            let request = self.themes.list.begin();
            let read = |client: &dyn super::client::Client| client.command(&args!["theme", "list"]);
            self.shared.call(ui, read, move |model, ui, result| {
                model.take_themes(request, answer(result));
                model.tell_corrections(ui);
            });
        }
        self.follow_arriving(ui);
        self.check_draft(ui);
        let down = ui.input().down;
        let (themes, state) = (&self.themes, &self.window.state);
        let draft = state.theme_draft.as_ref().filter(|_| themes.editing);
        let worn =
            draft.map(|draft| draft.look(themes.side, &state.look.accent, themes.checked.of(draft, down)));
        let worn = worn.as_ref().unwrap_or(&state.look);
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
            self.window.state.fonts = list.fonts.clone();
        }
    }

    /// What stays hard to read in the theme that is on, unless the user knows that already.
    pub fn unreadable(&self) -> &[Unreadable] {
        let look = &self.window.state.look;
        let is_known = self.themes.editing || self.window.state.colours_told.contains(&noted(look));
        if is_known { &[] } else { &look.unreadable }
    }

    /// What was said about the colours of this look is not said again.
    pub fn note_colours(&mut self) {
        let note = noted(&self.window.state.look);
        let told = &mut self.window.state.colours_told;
        if !told.contains(&note) {
            told.push(note);
            told.drain(..told.len().saturating_sub(TOLD));
        }
    }

    /// Says once for each theme which of its colours are drawn as others.
    fn tell_corrections(&mut self, ui: &mut Ui<'_>) {
        let look = &self.window.state.look;
        if self.themes.editing
            || look.corrections.is_empty()
            || self.window.state.colours_told.contains(&noted(look))
        {
            return;
        }
        let title = format!("Some colours of {} were hard to see", look.theme);
        let text = format!("Drawn a little lighter or darker: {}.", parts(&look.corrections));
        message(ui, title).description(text).action("Keep my colours", Command::KeepColours).key("colours");
        self.note_colours();
    }
}

/// How many looks the window remembers to have told about.
const TOLD: usize = 200;

/// `accent, quiet text`: what was corrected, on either side.
pub fn parts(corrections: &[Correction]) -> String {
    let mut names: Vec<_> = corrections.iter().map(|it| it.label.to_lowercase()).collect();
    names.sort_unstable();
    names.dedup();
    names.join(", ")
}

/// What the window remembers of the colours of `look` that are hard to see: another colour is another text.
fn noted(look: &Look) -> String {
    let changed = look.corrections.iter().map(|it| format!("{} {}", it.key, it.was));
    let left = look.unreadable.iter().map(|it| format!("{} {} {}", it.key, it.colours.0, it.colours.1));
    format!("{}: {}", look.theme, changed.chain(left).collect::<Vec<_>>().join(", "))
}
