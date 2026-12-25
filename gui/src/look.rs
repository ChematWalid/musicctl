//! What a theme says, as `musicctl theme list` gives it: [`crate::theme`] makes the colours and sizes of CPUI from it.

use std::collections::BTreeMap;
use std::sync::LazyLock;

use cpui::{Appearance, Color};
use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::theme::colour;

/// Every field by its key: `corners`, or `dark.background` for what each side has.
pub type Values = BTreeMap<String, Value>;

/// What `musicctl theme list` says of the present look; a test in `tests/test_themes.py` keeps it as it is.
const PRESENT: &str = include_str!("../assets/look.json");

/// What the GUI wears.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Look {
    /// The name of the theme.
    pub theme: String,
    /// As they are drawn: what is hard to see is corrected, unless the user keeps their colours.
    pub values: Values,
    pub corrections: Vec<Correction>,
    /// What stays hard to read.
    pub unreadable: Vec<Unreadable>,
    pub brightness: Brightness,
    /// Where the accent comes from: [`OF_THEME`], [`COVER`] or a colour.
    pub accent: String,
    /// What is wrong in the settings or in the file of a theme.
    pub problem: String,
}

/// Two colours that are too alike.
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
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

/// A colour that is drawn as another one, so that it can be seen.
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Correction {
    pub side: String,
    pub key: String,
    /// `Quiet text`
    pub label: String,
    pub was: String,
    pub now: String,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Brightness {
    Light,
    Dark,
    /// As the desktop is, also for one that a newer version knows.
    #[default]
    #[serde(other)]
    Desktop,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Side {
    Light,
    Dark,
}

pub const OF_THEME: &str = "theme";
pub const COVER: &str = "cover";

/// Which colour is the accent.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Accent {
    OfCover,
    /// The one of the theme, just as it says.
    Exact(Color),
    /// One that the user chose for every theme: lighter or darker where it could not be read.
    Fitted(Color),
}

static USUAL: LazyLock<Look> = LazyLock::new(|| {
    /// Without the values of [`Look::default`], which are these.
    fn read() -> Result<Look, serde_json::Error> {
        let look: Value = serde_json::from_str(PRESENT)?;
        Ok(Look {
            theme: serde_json::from_value(look["theme"].clone())?,
            values: serde_json::from_value(look["values"].clone())?,
            corrections: Vec::new(),
            unreadable: Vec::new(),
            brightness: Brightness::Desktop,
            accent: OF_THEME.into(),
            problem: String::new(),
        })
    }
    read().expect("assets/look.json is tested")
});

/// The present look, which is on when nothing else is chosen.
impl Default for Look {
    fn default() -> Self {
        USUAL.clone()
    }
}

impl Brightness {
    /// As the settings have it.
    pub fn word(self) -> &'static str {
        match self {
            Brightness::Light => "light",
            Brightness::Dark => "dark",
            Brightness::Desktop => "desktop",
        }
    }

    pub fn appearance(self) -> Appearance {
        match self {
            Brightness::Light => Appearance::Light,
            Brightness::Dark => Appearance::Dark,
            Brightness::Desktop => Appearance::System,
        }
    }
}

impl Side {
    pub const BOTH: [Side; 2] = [Side::Light, Side::Dark];

    pub fn name(self) -> &'static str {
        match self {
            Side::Light => "light",
            Side::Dark => "dark",
        }
    }
}

impl Look {
    /// The field `key`; that of the present look if this one has none that fits, as in a file that somebody changed.
    fn get<T>(&self, key: &str, read: impl Fn(&Value) -> Option<T>) -> T {
        let own = self.values.get(key).and_then(&read);
        own.or_else(|| USUAL.values.get(key).and_then(&read)).expect("the present look has every field")
    }

    pub fn number(&self, key: &str) -> f32 {
        self.get(key, |value| value.as_u64().map(|number| number as f32))
    }

    pub fn word(&self, key: &str) -> String {
        self.get(key, |value| value.as_str().map(str::to_owned))
    }

    pub fn colour(&self, side: Side, name: &str) -> Color {
        self.get(&format!("{}.{name}", side.name()), |value| colour(value.as_str()?))
    }

    /// The side that is used on a desktop with `side`: a theme may have only one.
    pub fn worn(&self, side: Side) -> Side {
        match self.word("sides").as_str() {
            "light" => Side::Light,
            "dark" => Side::Dark,
            _ => side,
        }
    }

    pub fn accent(&self, side: Side) -> Accent {
        let own = colour(&self.accent).map(Accent::Fitted);
        let of_theme = || {
            let word = self.word(&format!("{}.accent", side.name()));
            colour(&word).map_or(Accent::OfCover, Accent::Exact)
        };
        if self.accent == COVER { Accent::OfCover } else { own.unwrap_or_else(of_theme) }
    }

    /// Now playing and the year have the hues of the cover.
    pub fn stage_of_cover(&self) -> bool {
        self.word("now_playing") == COVER
    }
}
