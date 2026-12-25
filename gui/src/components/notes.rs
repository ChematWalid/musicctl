//! The notes of a release: Markdown as people read it. Nothing in it leads anywhere.

use cpui::Ui;

use crate::theme::{size, space};

#[derive(Debug, PartialEq)]
enum Block {
    Heading(String),
    /// How deep it is among the others, its number if it has one, and its text.
    Point(usize, String, String),
    Text(String),
    /// Lines as they are.
    Code(String),
}

#[derive(Clone, Copy, Debug, PartialEq)]
enum Look {
    Plain,
    Bold,
    Italic,
    Code,
}

/// What stands around words that look different. The longer of two that begin alike is first.
const MARKS: [(&str, Look); 3] = [("**", Look::Bold), ("*", Look::Italic), ("`", Look::Code)];
const FENCE: &str = "```";
const POINT: &str = "•";
/// So many spaces before a point put it below the last one.
const DEEPER: usize = 2;
const DEEPEST: usize = 3;

pub fn notes(ui: &mut Ui<'_>, text: &str) {
    for (i, block) in blocks(text).iter().enumerate() {
        ui.key(i, |ui| {
            if i > 0 && matches!(block, Block::Heading(_)) {
                ui.column().h(space::TIGHT).children(|_| {});
            }
            draw(ui, block);
        });
    }
}

fn draw(ui: &mut Ui<'_>, block: &Block) {
    match block {
        Block::Heading(text) => drop(ui.heading(text).w_fill()),
        Block::Text(text) => words(ui, text),
        Block::Code(text) => drop(ui.text(text).mono().text_sm().w_fill().selectable()),
        Block::Point(depth, sign, text) => {
            let row = ui.row().w_fill().pl(*depth as f32 * size::NOTES_STEP).gap(space::SMALL).items_start();
            row.children(|ui| {
                ui.text(sign);
                words(ui, text);
            });
        }
    }
}

fn words(ui: &mut Ui<'_>, text: &str) {
    let paragraph = ui.rich_text::<()>(|line| {
        for (look, part) in runs(text) {
            match look {
                Look::Plain => drop(line.text(part)),
                Look::Bold => drop(line.bold(part)),
                Look::Italic => drop(line.text(part).italic()),
                Look::Code => drop(line.code(part)),
            }
        }
    });
    paragraph.w_fill().selectable();
}

/// A line without a mark of its own goes on with the one before.
fn blocks(text: &str) -> Vec<Block> {
    let mut blocks = Vec::new();
    let (mut goes_on, mut is_code) = (false, false);
    for line in text.lines() {
        let words = line.trim();
        if words.starts_with(FENCE) {
            is_code = !is_code;
            goes_on = false;
            if is_code {
                blocks.push(Block::Code(String::new()));
            }
            continue;
        }
        if is_code {
            if let Some(Block::Code(code)) = blocks.last_mut() {
                let between = if code.is_empty() { "" } else { "\n" };
                *code = format!("{code}{between}{line}");
            }
            continue;
        }
        if words.is_empty() || is_rule(words) {
            goes_on = false;
        } else if let Some(title) = heading(words) {
            blocks.push(Block::Heading(title));
            goes_on = false;
        } else if let Some((sign, rest)) = point(words) {
            let depth = (line.len() - line.trim_start().len()) / DEEPER;
            blocks.push(Block::Point(depth.min(DEEPEST), sign, rest.to_owned()));
            goes_on = true;
        } else if let Some(Block::Point(_, _, text) | Block::Text(text)) =
            blocks.last_mut().filter(|_| goes_on)
        {
            *text = format!("{text} {words}");
        } else {
            blocks.push(Block::Text(words.to_owned()));
            goes_on = true;
        }
    }
    blocks.retain(|block| !matches!(block, Block::Code(code) if code.is_empty()));
    blocks
}

/// A line between parts, which the headings show too.
fn is_rule(words: &str) -> bool {
    words.len() >= 3 && ["-", "*", "_"].iter().any(|sign| words.replace(sign, "").trim().is_empty())
}

fn heading(words: &str) -> Option<String> {
    let title = words.trim_start_matches('#');
    let title = title.strip_prefix(' ').filter(|_| title.len() < words.len())?;
    Some(runs(title.trim()).into_iter().map(|(_, part)| part).collect())
}

fn point(words: &str) -> Option<(String, &str)> {
    if let Some(rest) = ["- ", "* ", "+ "].iter().find_map(|sign| words.strip_prefix(sign)) {
        return Some((POINT.to_owned(), rest.trim_start()));
    }
    let (number, rest) = words.split_once(". ")?;
    let is_number = !number.is_empty() && number.chars().all(|it| it.is_ascii_digit());
    is_number.then(|| (format!("{number}."), rest.trim_start()))
}

/// The parts of `text` with their looks. What has no second mark, as in "2 * 3", stays as it is.
fn runs(text: &str) -> Vec<(Look, String)> {
    let mut runs = Vec::new();
    let (mut plain, mut rest) = (String::new(), text);
    while let Some(first) = rest.chars().next() {
        if let Some((name, after)) = link(rest) {
            plain.push_str(name);
            rest = after;
        } else if let Some((look, inside, after)) = marked(rest) {
            runs.push((Look::Plain, std::mem::take(&mut plain)));
            runs.push((look, if look == Look::Code { inside.to_owned() } else { inside.replace('`', "") }));
            rest = after;
        } else {
            plain.push(first);
            rest = &rest[first.len_utf8()..];
        }
    }
    runs.push((Look::Plain, plain));
    runs.retain(|(_, part)| !part.is_empty());
    runs
}

/// The words that `text` begins with a mark around them, and what follows.
fn marked(text: &str) -> Option<(Look, &str, &str)> {
    MARKS.iter().find_map(|(mark, look)| {
        let (inside, after) = text.strip_prefix(mark)?.split_once(mark)?;
        (!inside.is_empty() && inside.trim() == inside).then_some((*look, inside, after))
    })
}

/// The words of a link or picture that `text` begins with, and what follows.
fn link(text: &str) -> Option<(&str, &str)> {
    let (name, rest) = text.strip_prefix("![").or(text.strip_prefix('['))?.split_once("](")?;
    let (_, after) = rest.split_once(')')?;
    (!name.contains(['[', ']'])).then_some((name, after))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn point(depth: usize, sign: &str, text: &str) -> Block {
        Block::Point(depth, sign.into(), text.into())
    }

    #[test]
    fn headings_points_and_wrapped_lines_are_told_apart() {
        let text = "## What is **new**\r\n\r\nTwo lines\nof one text.\n\n- First\n  goes on\n  * Below\n1. One\n---\n\
                    ```sh\nmusicctl  update\n# no heading\n```\n#460 is no heading\n```";
        let expected = [
            Block::Heading("What is new".into()),
            Block::Text("Two lines of one text.".into()),
            point(0, "•", "First goes on"),
            point(1, "•", "Below"),
            point(0, "1.", "One"),
            Block::Code("musicctl  update\n# no heading".into()),
            Block::Text("#460 is no heading".into()),
        ];
        assert_eq!(blocks(text), expected);
    }

    #[test]
    fn no_mark_is_left_and_nothing_is_lost() {
        let look = |text: &str| runs(text);
        assert_eq!(
            look("**Themes**: see [the guide](https://x.y/z), `a * b` and *more* é"),
            [
                (Look::Bold, "Themes".into()),
                (Look::Plain, ": see the guide, ".into()),
                (Look::Code, "a * b".into()),
                (Look::Plain, " and ".into()),
                (Look::Italic, "more".into()),
                (Look::Plain, " é".into()),
            ]
        );
        for plain in ["2 * 3 * 4", "a ** b", "[x] done", "snake_case_name", "`", "**", "[a](b"] {
            assert_eq!(look(plain), [(Look::Plain, plain.to_owned())], "{plain}");
        }
    }
}
