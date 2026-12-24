//! Rules in plain words.

use super::{ORDERS, Rule};
use crate::text::{capital, clock};

impl Rule {
    /// "Genre Jazz, played at least 3 times; at most 50, most played first".
    pub fn describe(&self) -> String {
        let mut parts = Vec::new();
        let mut say = |yes: bool, text: String| parts.extend(yes.then_some(text));
        say(!self.source.is_empty(), format!("from {}", list(&self.source, "or")));
        say(!self.genre.is_empty(), format!("genre {}", list(&self.genre, "or")));
        say(!self.artist.is_empty(), format!("by {}", list(&self.artist, "or")));
        say(!self.title.is_empty(), format!("title like “{}”", self.title));
        match (self.year_min, self.year_max) {
            (0, 0) => {}
            (from, 0) => say(true, format!("from {from} or later")),
            (0, to) => say(true, format!("from {to} or earlier")),
            (from, to) if from == to => say(true, format!("from {from}")),
            (from, to) => say(true, format!("from {from} to {to}")),
        }
        let length = |seconds: u32| clock(f64::from(seconds));
        say(self.duration_min > 0, format!("at least {} long", length(self.duration_min)));
        say(self.duration_max > 0, format!("at most {} long", length(self.duration_max)));
        say(!self.in_playlist.is_empty(), format!("in {}", list(&self.in_playlist, "and")));
        say(!self.not_in_playlist.is_empty(), format!("not in {}", list(&self.not_in_playlist, "or")));
        self.describe_plays(&mut say);
        say(self.added_within_days > 0, format!("added in the last {}", days(self.added_within_days)));
        describe_filter(&self.filter, &mut say);
        if parts.is_empty() {
            parts.push("every song in the library".into());
        }
        let mut text = capital(&parts.join(", "));
        let order = ORDERS.iter().find(|(key, ..)| *key == self.sort);
        let order = order.map(|&(_, usual, reversed)| if self.reverse { reversed } else { usual });
        let order = order.filter(|_| self.sort != "none" || self.reverse);
        let limit = (self.limit > 0).then(|| format!("at most {}", self.limit));
        let end = limit.into_iter().chain(order.map(str::to_owned)).collect::<Vec<_>>().join(", ");
        if !end.is_empty() {
            text = format!("{text}; {end}");
        }
        text
    }

    fn describe_plays(&self, say: &mut impl FnMut(bool, String)) {
        let within = match self.played_within_days {
            0 => String::new(),
            n => format!(" in the last {}", days(n)),
        };
        if self.never_played || self.played_max == 0 {
            let text = if within.is_empty() { "never played".into() } else { format!("not played{within}") };
            return say(true, text);
        }
        let (least, most) = (self.played_min, self.played_max);
        say(least > 0, format!("played at least {}{within}", times(least)));
        if let Ok(most) = u32::try_from(most) {
            let within = if least > 0 { "" } else { within.as_str() };
            say(true, format!("played at most {}{within}", times(most)));
        } else if least == 0 {
            say(!within.is_empty(), format!("with the plays{within}"));
        }
    }
}

/// The terms about plays and dates in words; any other filter as it was written.
///
/// It says "Played at least 3 times, not in the last 180 days", but not without the first part.
fn describe_filter(filter: &str, say: &mut impl FnMut(bool, String)) {
    let term = |text: &str| {
        let at = text.find(|c: char| !c.is_ascii_lowercase() && c != '_')?;
        let (field, rest) = text.split_at(at);
        let digits = rest.find(|c: char| c.is_ascii_digit())?;
        let (operator, number) = rest.split_at(digits);
        let n: u32 = number.parse().ok()?;
        match (field, operator) {
            ("plays", ":" | "=") if n == 0 => Some("never played".into()),
            ("plays", ":" | "=") => Some(format!("played {}", times(n))),
            ("plays", ">=") => Some(format!("played at least {}", times(n))),
            ("plays", ">") => Some(format!("played more than {}", times(n))),
            ("plays", "<=") => Some(format!("played at most {}", times(n))),
            ("plays", "<") => Some(format!("played fewer than {}", times(n))),
            ("last_played", ">" | ">=") => Some(format!("not in the last {}", days(n))),
            ("last_played", "<" | "<=") => Some(format!("played in the last {}", days(n))),
            ("added", ">" | ">=") => Some(format!("added more than {} ago", days(n))),
            ("added", "<" | "<=") => Some(format!("added in the last {}", days(n))),
            _ => None,
        }
    };
    let words = filter.split_whitespace().filter(|word| !word.eq_ignore_ascii_case("and"));
    let mut terms: Option<Vec<String>> = words.map(term).collect();
    match &mut terms {
        Some(terms) => {
            if let Some(first) = terms.first_mut()
                && let Some(rest) = first.strip_prefix("not in")
            {
                *first = format!("not played in{rest}");
            }
            say(!terms.is_empty(), terms.join(", "));
        }
        None => say(true, format!("matching “{}”", filter.trim())),
    }
}

fn times(n: u32) -> String {
    if n == 1 { "once".into() } else { format!("{n} times") }
}

fn days(n: u32) -> String {
    if n == 1 { "day".into() } else { format!("{n} days") }
}

/// "A, B or C".
fn list(names: &[String], last: &str) -> String {
    match names {
        [names @ .., end] if !names.is_empty() => format!("{} {last} {end}", names.join(", ")),
        _ => names.concat(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn words(rule: &str) -> String {
        serde_json::from_str::<Rule>(rule).unwrap().describe()
    }

    #[test]
    fn rules_read_like_sentences() {
        assert_eq!(
            words(r#"{"where": "plays>=3 last_played>=180", "sort": "plays", "limit": 50}"#),
            "Played at least 3 times, not in the last 180 days; at most 50, most played first"
        );
        assert_eq!(words("{}"), "Every song in the library");
        assert_eq!(
            words(
                r#"{"genre": ["Jazz", "Soul"], "artist": ["A", "B", "C"], "year_min": 1990, "year_max": 1999}"#
            ),
            "Genre Jazz or Soul, by A, B or C, from 1990 to 1999"
        );
        assert_eq!(
            words(
                r#"{"played_min": 1, "played_max": 4, "played_within_days": 30, "sort": "added", "reverse": true}"#
            ),
            "Played at least once in the last 30 days, played at most 4 times; oldest first"
        );
        assert_eq!(
            words(r#"{"never_played": true, "duration_max": 200}"#),
            "At most 3:20 long, never played"
        );
        assert_eq!(words(r#"{"where": "last_played>90"}"#), "Not played in the last 90 days");
        assert_eq!(words(r#"{"where": "genre:rap OR plays>3"}"#), "Matching “genre:rap OR plays>3”");
    }

    #[test]
    fn rules_are_sent_without_what_is_not_theirs() {
        let rule: Rule =
            serde_json::from_str(r#"{"name": "X", "built": true, "tracks": 3, "where": "a"}"#).unwrap();
        let sent: serde_json::Value = serde_json::from_str(&rule.json()).unwrap();
        assert!(sent.get("name").is_none() && sent.get("tracks").is_none() && sent.get("built").is_none());
        assert_eq!((&sent["where"], &sent["played_max"]), (&"a".into(), &(-1).into()));
    }
}
