//! Times in the text of lyrics, as somebody sets them by ear.

use std::fmt;
use std::ops::Range;

const HUNDREDTHS: u64 = 100;
const MINUTE: u64 = 60 * HUNDREDTHS;

/// A time to be written in front of a line or a word.
#[derive(Debug, PartialEq)]
pub struct SetTime {
    /// What it takes the place of: the time that is there, or nothing.
    pub range: Range<usize>,
    pub text: String,
    /// Where the cursor goes after it: to the next line or word, or to the end of the last one.
    pub next: usize,
    pub says: String,
}

/// The time `seconds` for the line of `text` that the cursor at `caret` is in.
pub fn line_time(text: &str, caret: usize, seconds: f64) -> SetTime {
    let before = text.get(..caret).unwrap_or(text);
    let start = before.rfind('\n').map_or(0, |at| at + 1);
    let line = text[start..].split('\n').next().unwrap_or_default();
    let old = time_in_front(line);
    let at = Stamp::of(seconds);
    let time = format!("[{at}] ");
    let end = start + line.len() - old + time.len();
    let is_last = start + line.len() == text.len();
    let number = line_number(text, caret);
    SetTime {
        range: start..start + old,
        next: if is_last { end } else { end + 1 },
        text: time,
        says: format!("Line {number} begins at {}", at.in_words()),
    }
}

/// The time `seconds` for the word of `text` that the cursor at `caret` is in. That of the first word is the one of its
/// line too.
pub fn word_time(text: &str, caret: usize, seconds: f64) -> SetTime {
    let start = text.get(..caret).unwrap_or(text).rfind('\n').map_or(0, |at| at + 1);
    let words = words_of(text, start);
    let Some(place) = words.iter().rposition(|word| word.stamp <= caret).or((!words.is_empty()).then_some(0))
    else {
        return line_time(text, caret, seconds);
    };
    let (word, at) = (&words[place], Stamp::of(seconds));
    let (from, time) =
        if place == 0 { (start, format!("[{at}] <{at}>")) } else { (word.stamp, format!("<{at}>")) };
    let next_line = || {
        let breaks = text[word.end..].match_indices('\n').map(|(at, _)| word.end + at + 1);
        breaks.filter_map(|start| words_of(text, start).first().map(|word| word.letters)).next()
    };
    let next = words.get(place + 1).map(|word| word.letters).or_else(next_line).unwrap_or(word.end);
    SetTime {
        range: from..word.letters,
        next: next - (word.letters - from) + time.len(),
        text: time,
        says: format!("“{}” begins at {}", &text[word.letters..word.end], at.in_words()),
    }
}

/// A word with the places where it begins with its time and without it.
struct TimedWord {
    stamp: usize,
    letters: usize,
    end: usize,
}

/// The words of the line of `text` that begins at `start`. They are apart where there is a space or a time.
fn words_of(text: &str, start: usize) -> Vec<TimedWord> {
    let line = text[start..].split('\n').next().unwrap_or_default();
    let (mut at, mut words) = (time_in_front(line), Vec::new());
    while at < line.len() {
        let stamp = at;
        at += word_times(&line[at..]);
        let letters = at;
        let ends = |(step, c): (usize, char)| {
            (c.is_whitespace() || (step > 0 && word_times(&line[letters + step..]) > 0)).then_some(step)
        };
        at += line[at..].char_indices().find_map(ends).unwrap_or(line.len() - at);
        if at > letters {
            words.push(TimedWord { stamp: start + stamp, letters: start + letters, end: start + at });
        }
        at += line[at..].len() - line[at..].trim_start().len();
    }
    words
}

/// How long the times of words at the beginning of `text` are, with the spaces after them.
fn word_times(text: &str) -> usize {
    let rest = behind_time(text, '<', '>').map(str::trim_start);
    rest.map_or(0, |rest| text.len() - rest.len() + word_times(rest))
}

/// How long the time in front of `line` is, with the spaces after it.
fn time_in_front(line: &str) -> usize {
    behind_time(line.trim_start(), '[', ']').map_or(0, |words| line.len() - words.trim_start().len())
}

/// What comes after the time at the beginning of `text`, if there is one between `open` and `close`.
fn behind_time(text: &str, open: char, close: char) -> Option<&str> {
    let (time, rest) = text.strip_prefix(open)?.split_once(close)?;
    let is_time = time.contains(':') && time.chars().all(|c| c.is_ascii_digit() || ":.".contains(c));
    is_time.then_some(rest)
}

/// A time as lyrics have it: minutes, seconds and hundredths.
#[derive(Clone, Copy)]
struct Stamp(u64, u64, u64);

impl Stamp {
    fn of(seconds: f64) -> Stamp {
        let at = (seconds.max(0.0) * HUNDREDTHS as f64).round() as u64;
        Stamp(at / MINUTE, at % MINUTE / HUNDREDTHS, at % HUNDREDTHS)
    }

    fn in_words(self) -> String {
        let Stamp(minutes, seconds, hundredths) = self;
        format!("{minutes}:{seconds:02}.{hundredths:02}")
    }
}

impl fmt::Display for Stamp {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let Stamp(minutes, seconds, hundredths) = self;
        write!(f, "{minutes:02}:{seconds:02}.{hundredths:02}")
    }
}

/// The number of the line of `text` that the cursor at `caret` is in, counted from 1.
pub fn line_number(text: &str, caret: usize) -> usize {
    text.get(..caret).unwrap_or(text).matches('\n').count() + 1
}

/// Where the line `number` of `text` begins, counted from 1.
pub fn line_start(text: &str, number: usize) -> usize {
    text.split_inclusive('\n').take(number.saturating_sub(1)).map(str::len).sum()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_time_goes_in_front_of_its_line_and_the_cursor_to_the_next() {
        let set = |text: &str, caret: usize, seconds: f64| {
            let time = line_time(text, caret, seconds);
            let mut text = text.to_owned();
            text.replace_range(time.range, &time.text);
            (text, time.next, time.says)
        };
        let (text, next, says) = set("one\ntwo", 2, 21.0);
        assert_eq!((text.as_str(), next), ("[00:21.00] one\ntwo", 15));
        assert_eq!(says, "Line 1 begins at 0:21.00");
        let (text, next, says) = set(&text, next, 62.345);
        assert_eq!((text.as_str(), next), ("[00:21.00] one\n[01:02.35] two", text.len()));
        assert_eq!(says, "Line 2 begins at 1:02.35");
        assert_eq!(set("[00:21.00]  ليل", 14, 3.0).0, "[00:03.00] ليل", "in place of the one that is there");
        assert_eq!(set("[Chorus]\n", 3, 3.0).0, "[00:03.00] [Chorus]\n");
        assert_eq!(set("", 0, 3.0), ("[00:03.00] ".into(), 11, "Line 1 begins at 0:03.00".into()));
    }

    #[test]
    fn a_line_is_found_by_its_number() {
        assert_eq!([1, 2, 3, 9].map(|number| line_start("ab\n\ncd", number)), [0, 3, 4, 6]);
    }

    #[test]
    fn a_time_goes_in_front_of_its_word_and_the_cursor_to_the_next() {
        let set = |text: &str, caret: usize, seconds: f64| {
            let time = word_time(text, caret, seconds);
            let mut text = text.to_owned();
            text.replace_range(time.range, &time.text);
            (text.clone(), text[time.next..].to_owned(), time.says)
        };
        let text = "[00:01.00] <00:01.00>One <00:01.50>two\n\n[00:03.00] Three";
        let at = |word: &str| text.find(word).unwrap();
        let (now, rest, says) = set(text, at("One") + 1, 1.2);
        assert_eq!(now, text.replace("00:01.00", "00:01.20"), "the line begins with its first word");
        assert_eq!((rest.split('\n').next(), says.as_str()), (Some("two"), "“One” begins at 0:01.20"));
        for caret in [at("two"), at("two") + 3, at("<00:01.50") + 2] {
            let (now, rest, _) = set(text, caret, 2.0);
            assert_eq!(now, text.replace("00:01.50", "00:02.00"), "{caret}");
            assert_eq!(rest, "Three", "it goes over the empty line");
        }
        assert_eq!(set(text, text.len(), 3.5).0, text.replace("[00:03.00] ", "[00:03.50] <00:03.50>"));
        assert_eq!(set("[00:01.00] يا ليل", "[00:01.00] يا ل".len(), 2.0).0, "[00:01.00] يا <00:02.00>ليل");
        assert_eq!(
            set("[00:01.00] <00:01.00>月<00:01.50>亮", 24, 2.0).0,
            "[00:01.00] <00:01.00>月<00:02.00>亮"
        );
        assert_eq!(set("[00:01.00] I <3 you", 13, 2.0).0, "[00:01.00] I <00:02.00><3 you");
        assert_eq!(set("[00:01.00] ", 11, 2.0).0, "[00:02.00] ", "a pause has no words");
    }
}
