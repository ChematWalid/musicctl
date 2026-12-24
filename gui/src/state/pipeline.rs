//! The pipelines that pick some of the tracks, and the positions that moves go to.

use super::library::{SEARCH_LIMIT, Source};

/// Start of a pipeline: `files` (none: everything) of `source`, in its order. The user's filter never
/// becomes part of a pipeline, where a `|` in it would start another stage.
pub fn pick(source: &Source, files: &[String]) -> String {
    pick_from(source, files, "list")
}

/// The same with every copy of a song that a playlist has several times.
pub fn pick_each(source: &Source, files: &[String]) -> String {
    pick_from(source, files, "list --repeats")
}

fn pick_from(source: &Source, files: &[String], list: &str) -> String {
    let tracks = match source {
        Source::Library => "library".to_owned(),
        Source::Playlist(name) => format!("{list} -- {}", quote(name)),
        Source::Artist(name) => format!("artist -- {}", quote(name)),
        Source::Album { artist, album } => {
            format!("album --artist {} -- {}", quote(artist), quote(album))
        }
        Source::Search(words) => format!("search --limit {SEARCH_LIMIT} -- {}", quote(words)),
        Source::Within { playlist, words } => {
            format!("search --limit {SEARCH_LIMIT} --in {} -- {}", quote(playlist), quote(words))
        }
    };
    if files.is_empty() { tracks } else { format!("{tracks} | where file~{}", file_pattern(files)) }
}

/// `text` as one argument of a pipeline stage (`musicctl/query/lexer.py`).
pub fn quote(text: &str) -> String {
    format!("\"{}\"", text.replace('\\', r"\\").replace('"', "\\\""))
}

/// The filter for songs whose `field` is `value`. Filter values have no escape: one with a quote stands between
/// those of the other kind, and one with both is a pattern.
pub fn is(field: &str, value: &str) -> String {
    if !value.contains('"') {
        format!("{field}=\"{value}\"")
    } else if !value.contains('\'') {
        format!("{field}='{value}'")
    } else {
        format!("{field}~{}", file_pattern(&[value.to_owned()]))
    }
}

/// Quoted regular expression that matches exactly `files`. Filter values have no escape for quotes,
/// so special characters are written as `\xNN`, which the pipeline and the filter parser pass on.
fn file_pattern(files: &[String]) -> String {
    let mut pattern = String::from("\"^(?-i:");
    for (i, file) in files.iter().enumerate() {
        if i > 0 {
            pattern.push('|');
        }
        for c in file.chars() {
            if c.is_ascii_alphanumeric() || !c.is_ascii() || " -_,&".contains(c) {
                pattern.push(c);
            } else {
                pattern.push_str(&format!("\\x{:02x}", u32::from(c)));
            }
        }
    }
    pattern + ")\\Z\""
}

/// The `--to` of `playlist move` that drops the entries at `positions` (from 1) into the gap before
/// row `gap` (from 0) of the list as it is now. `None`: they are there already.
pub fn move_target(positions: &[usize], gap: usize) -> Option<usize> {
    let before = positions.iter().filter(|&&p| p <= gap).count();
    let to = gap - before + 1;
    let there = positions.iter().enumerate().all(|(i, &p)| p == to + i);
    (!there && !positions.is_empty()).then_some(to)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pipelines_quote_text() {
        assert_eq!(pick(&Source::Library, &[]), "library");
        let name = Source::Playlist(r#"Don't | "x" \ (y)"#.into());
        assert_eq!(pick(&name, &[]), r#"list -- "Don't | \"x\" \\ (y)""#);
        let album = Source::Album { artist: "A \"x\"".into(), album: "-B".into() };
        assert_eq!(pick(&album, &[]), r#"album --artist "A \"x\"" -- "-B""#);
        assert_eq!(
            pick(&Source::Search("a b".into()), &["It\"s (é) $1.mp3".into(), "b".into()]),
            r#"search --limit 500 -- "a b" | where file~"^(?-i:It\x22s \x28é\x29 \x241\x2emp3|b)\Z""#
        );
    }

    #[test]
    fn a_filter_value_may_have_quotes() {
        assert_eq!(is("genre", r"Don't \ (x)"), r#"genre="Don't \ (x)""#);
        assert_eq!(is("genre", "7\" mix"), "genre='7\" mix'");
        assert_eq!(is("genre", "7\" 'x'"), r#"genre~"^(?-i:7\x22 \x27x\x27)\Z""#);
    }

    /// `moved` is what a b c d e becomes when the entries are removed, and inserted as a block at the target.
    #[test]
    fn moves_go_to_the_gap() {
        let moved = |positions: &[usize], gap| {
            move_target(positions, gap).map(|to| {
                let mut rest: Vec<_> =
                    "abcde".chars().enumerate().filter(|(i, _)| !positions.contains(&(i + 1))).collect();
                let block = positions.iter().map(|&p| (p, "abcde".chars().nth(p - 1).unwrap()));
                rest.splice(to - 1..to - 1, block);
                rest.into_iter().map(|(_, c)| c).collect::<String>()
            })
        };
        assert_eq!(moved(&[1], 3).as_deref(), Some("bcade"));
        assert_eq!(moved(&[4], 1).as_deref(), Some("adbce"));
        assert_eq!(moved(&[1, 5], 3).as_deref(), Some("bcaed"));
        assert_eq!(moved(&[2], 5).as_deref(), Some("acdeb"));
        assert_eq!(moved(&[2], 1), None);
        assert_eq!(moved(&[2], 2), None);
        assert_eq!(moved(&[2, 3], 2), None);
    }
}
