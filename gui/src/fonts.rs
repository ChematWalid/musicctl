//! The fonts that the user chose, as `musicctl theme list` tells them, and what became of them.
//!
//! CPUI takes fonts only when the program starts, so what is chosen later is worn from the next start on.

use std::collections::BTreeMap;
use std::time::UNIX_EPOCH;

use cpui::{FontError, FontSpec};
use serde::{Deserialize, Serialize};

/// The settings, without the group `gui`.
pub const TEXTS: &str = "font";
pub const TITLES: &str = "title_font";

/// What musicctl says; an empty name is the usual font.
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Fonts {
    pub font: String,
    pub title_font: String,
    /// Why one that was chosen is not on, by its setting.
    pub problems: BTreeMap<String, String>,
    /// The file that says so, and when it was changed.
    pub settings: String,
    pub stamp: String,
}

/// Those that this GUI started with.
#[derive(Clone, Debug, Default)]
pub struct Worn {
    pub fonts: Fonts,
    /// What was asked for.
    asked: Fonts,
}

impl Fonts {
    pub fn of(&self, setting: &str) -> &str {
        if setting == TITLES { &self.title_font } else { &self.font }
    }

    /// Whether the settings are still those that this is from.
    pub fn is_current(&self) -> bool {
        let changed = std::fs::metadata(&self.settings).and_then(|file| file.modified());
        let since = changed.ok().and_then(|time| time.duration_since(UNIX_EPOCH).ok());
        !self.settings.is_empty() && self.stamp == since.unwrap_or_default().as_nanos().to_string()
    }

    fn is_same(&self, other: &Fonts) -> bool {
        (&self.font, &self.title_font) == (&other.font, &other.title_font)
    }
}

impl Worn {
    /// Leaves out what cannot be drawn with, as CPUI would do without a word.
    pub fn of(asked: &Fonts) -> Worn {
        Worn::checked(asked, |name| FontSpec::Name(name.to_owned()).check())
    }

    fn checked(asked: &Fonts, check: impl Fn(&str) -> Result<(), FontError>) -> Worn {
        let mut fonts = Fonts { problems: BTreeMap::new(), ..asked.clone() };
        for (key, name) in [(TEXTS, &mut fonts.font), (TITLES, &mut fonts.title_font)] {
            if !name.is_empty()
                && let Err(error) = check(name)
            {
                fonts.problems.insert(key.to_owned(), why(name, error));
                name.clear();
            }
        }
        Worn { fonts, asked: asked.clone() }
    }

    /// Whether another start is needed for what is chosen `now`.
    pub fn waits_for(&self, now: &Fonts) -> bool {
        !self.asked.is_same(now)
    }

    /// Why the font for `setting`, of those chosen `now`, is not on.
    pub fn problem<'a>(&'a self, now: &'a Fonts, setting: &str) -> Option<&'a str> {
        let same = self.asked.of(setting) == now.of(setting);
        let own = self.fonts.problems.get(setting).filter(|_| same && !now.of(setting).is_empty());
        now.problems.get(setting).or(own).map(String::as_str)
    }
}

/// Says that `name` cannot be used, and what is on instead.
pub fn why(name: &str, error: FontError) -> String {
    let what = if error == FontError::NotFound { "is not installed" } else { "is damaged" };
    format!("The font “{name}” {what}. The usual one is on instead.")
}

#[cfg(test)]
mod tests {
    use super::*;

    fn chosen(font: &str, title_font: &str) -> Fonts {
        Fonts { font: font.into(), title_font: title_font.into(), ..Fonts::default() }
    }

    #[test]
    fn a_font_that_cannot_be_drawn_is_left_out_and_said() {
        let now = chosen("Broken", "Fine");
        let worn = Worn::checked(&now, |name| match name {
            "Broken" => Err(FontError::Unsupported),
            _ => Ok(()),
        });
        assert_eq!((worn.fonts.of(TEXTS), worn.fonts.of(TITLES)), ("", "Fine"));
        assert!(!worn.waits_for(&now), "another start changes nothing");
        assert!(worn.problem(&now, TEXTS).unwrap().contains("“Broken” is damaged"));
        assert_eq!(worn.problem(&now, TITLES), None);
        let other = chosen("Other", "Fine");
        assert!(worn.waits_for(&other) && worn.problem(&other, TEXTS).is_none());
    }

    #[test]
    fn a_font_that_nobody_has_is_not_installed() {
        let now = chosen("No such font 9f3a", "");
        let worn = Worn::of(&now);
        assert_eq!(worn.fonts.of(TEXTS), "");
        assert!(worn.problem(&now, TEXTS).unwrap().contains("is not installed"));
    }

    #[test]
    fn it_is_known_when_the_settings_were_changed() {
        let file = std::env::temp_dir().join(format!("musicctl-gui-fonts-{}.toml", std::process::id()));
        std::fs::write(&file, "").unwrap();
        let time = file.metadata().unwrap().modified().unwrap().duration_since(UNIX_EPOCH).unwrap();
        let mut fonts = Fonts { settings: file.display().to_string(), ..Fonts::default() };
        assert!(!fonts.is_current() && !Fonts::default().is_current());
        fonts.stamp = time.as_nanos().to_string();
        assert!(fonts.is_current());
        std::fs::remove_file(&file).unwrap();
        assert!(!fonts.is_current());
        fonts.stamp = "0".into();
        assert!(fonts.is_current(), "there was no file, and there is none");
    }
}
