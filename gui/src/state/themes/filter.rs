//! Which of the many themes are shown.

use super::Theme;

/// Which themes are shown.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Filter {
    pub kind: Kind,
    /// Words of the name, the family or what it is about.
    pub words: String,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Kind {
    #[default]
    All,
    Light,
    Dark,
    Pink,
    Colourful,
    Own,
}

impl Kind {
    pub const EACH: [(Kind, &str); 6] = [
        (Kind::All, "All"),
        (Kind::Light, "Light"),
        (Kind::Dark, "Dark"),
        (Kind::Pink, "Pink"),
        (Kind::Colourful, "Colourful"),
        (Kind::Own, "Yours"),
    ];

    fn has(self, theme: &Theme) -> bool {
        let tagged = |tag: &str| theme.tags.iter().any(|it| it == tag);
        match self {
            Kind::All => true,
            Kind::Light => tagged("light"),
            Kind::Dark => tagged("dark"),
            Kind::Pink => tagged("pink"),
            Kind::Colourful => tagged("colourful"),
            Kind::Own => theme.own,
        }
    }
}

impl Filter {
    pub fn fits(&self, theme: &Theme) -> bool {
        let text = [&theme.name, &theme.family, &theme.about].map(|it| it.to_lowercase()).join(" ");
        self.kind.has(theme) && self.words.to_lowercase().split_whitespace().all(|word| text.contains(word))
    }
}
