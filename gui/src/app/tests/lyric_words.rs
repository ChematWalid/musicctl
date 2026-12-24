//! The line that is sung: which of its words are marked, and where they are.

use cpui::Rect;

use super::*;

const ENGLISH: [&str; 3] = ["One ", "two ", "three"];
const ARABIC: [&str; 3] = ["مهما ", "يطول ", "النوى"];
const MIXED: [&str; 3] = ["قبل ", "last ", "shot؟"];

/// Its words begin one second after another, the first one half a second after the line.
fn timed(start: f64, words: &[&str]) -> Value {
    let times = (0..).map(|n| start + 0.5 + f64::from(n));
    let timed: Vec<_> =
        words.iter().zip(times).map(|(text, at)| json!({"start": at, "text": text})).collect();
    json!({"start": start, "end": start + 4.0, "text": words.concat(), "words": timed})
}

fn untimed(start: f64, words: &[&str]) -> Value {
    json!({"start": start, "end": start + 4.0, "text": words.concat(), "words": []})
}

/// Whether something in `place` has a colour: words that are not marked are grey.
fn is_marked(harness: &Harness<Gui>, place: Rect) -> bool {
    let shot = harness.snapshot();
    let rows = place.y as usize..(place.y + place.h) as usize;
    let mut pixels = rows.flat_map(|y| {
        (place.x as usize..(place.x + place.w) as usize)
            .map(move |x| shot.pixels[y * shot.width as usize + x].to_be_bytes())
    });
    pixels.any(|[_, r, g, b]| r.max(g).max(b) - r.min(g).min(b) > 60)
}

/// The parts of `line` from left to right, each with whether it is marked, and the place of all of it.
fn parts(harness: &Harness<Gui>, line: &[&str]) -> (Vec<(String, bool)>, (f32, f32)) {
    let whole = line.concat();
    let is_part = |name: &str| !name.is_empty() && (whole.starts_with(name) || whole.ends_with(name));
    let links = harness.all(Role::Link).into_iter();
    let mut found: Vec<_> = links.filter(|link| link.name().is_some_and(is_part)).collect();
    found.sort_by(|a, b| a.rect().x.total_cmp(&b.rect().x));
    let (first, last) = (found.first().unwrap().rect(), found.last().unwrap().rect());
    let named = found.iter().map(|it| (it.name().unwrap().to_owned(), is_marked(harness, it.rect())));
    (named.collect(), (first.x, last.x + last.w))
}

/// Asserts what `line` looks like at `position`: its parts from left to right, and which are marked.
#[track_caller]
fn assert_at(
    (client, harness): &mut (Arc<Fake>, Harness<Gui>),
    line: &[&str],
    position: f64,
    expected: &[(&str, bool)],
) {
    play(client, harness, "Song.mp3", position);
    let expected: Vec<_> = expected.iter().map(|&(text, marked)| (text.to_owned(), marked)).collect();
    assert_eq!(parts(harness, line).0, expected, "at {position}");
}

#[test]
fn a_word_is_marked_from_when_it_is_sung() {
    let lines = json!([timed(10.0, &ENGLISH), timed(14.0, &["Next ", "line"])]);
    let mut gui = start_song(Setup::new(), lines, 9.0);
    assert_at(&mut gui, &ENGLISH, 9.0, &[("One two three", false)]);
    assert_at(&mut gui, &ENGLISH, 10.2, &[("One two three", false)]);
    assert_at(&mut gui, &ENGLISH, 10.5, &[("One ", true), ("two three", false)]);
    assert_at(&mut gui, &ENGLISH, 11.2, &[("One ", true), ("two three", false)]);
    assert_at(&mut gui, &ENGLISH, 11.5, &[("One two ", true), ("three", false)]);
    assert_at(&mut gui, &ENGLISH, 13.6, &[("One two three", true)]);

    assert_at(&mut gui, &ENGLISH, 14.6, &[("One two three", false)]);
    assert_at(&mut gui, &["Next ", "line"], 14.6, &[("Next ", true), ("line", false)]);

    assert_at(&mut gui, &ENGLISH, 11.6, &[("One two ", true), ("three", false)]);
    assert_at(&mut gui, &["Next ", "line"], 11.6, &[("Next line", false)]);
    gui.1.advance(Duration::from_secs(1));
    assert_eq!(parts(&gui.1, &ENGLISH).0, [("One two three".to_owned(), true)], "nobody has to say so");
}

#[test]
fn arabic_words_are_marked_from_the_right() {
    let mut gui = start_song(Setup::new(), json!([timed(10.0, &ARABIC)]), 9.0);
    assert_at(&mut gui, &ARABIC, 9.0, &[("مهما يطول النوى", false)]);
    assert_at(&mut gui, &ARABIC, 10.6, &[("يطول النوى", false), ("مهما ", true)]);
    assert_at(&mut gui, &ARABIC, 11.6, &[("النوى", false), ("مهما يطول ", true)]);
    assert_at(&mut gui, &ARABIC, 12.6, &[("مهما يطول النوى", true)]);
}

/// Also with words of both directions, whose order the whole line decides.
#[test]
fn a_line_stays_where_it_is_while_its_words_are_marked() {
    for words in [ENGLISH, ARABIC, MIXED] {
        let (client, mut harness) = start_song(Setup::new(), json!([timed(10.0, &words)]), 9.0);
        let (_, before) = parts(&harness, &words);
        for position in [10.6, 11.6, 12.6] {
            play(&client, &mut harness, "Song.mp3", position);
            let (_, now) = parts(&harness, &words);
            assert!(
                (now.0 - before.0).abs() < 1.0 && (now.1 - before.1).abs() < 1.0,
                "{words:?} {before:?} {now:?}"
            );
        }
        picture(&harness, &format!("lyrics-{}", words[0].trim()));
    }
}

#[test]
fn without_word_times_the_whole_line_is_marked() {
    for words in [ENGLISH, ARABIC] {
        let lines = json!([untimed(10.0, &words), untimed(14.0, &["♪"])]);
        let mut gui = start_song(Setup::new(), lines, 9.0);
        let whole = words.concat();
        let (_, before) = parts(&gui.1, &words);
        for (position, marked) in [(9.0, false), (10.2, true), (14.2, false), (13.0, true)] {
            assert_at(&mut gui, &words, position, &[(&whole, marked)]);
            assert_eq!(parts(&gui.1, &words).1, before);
        }
    }
}
