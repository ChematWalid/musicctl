//! Command lines as the log has them.

/// Longest command line in the log (`MAX_TEXT` in `musicctl/core/activity.py`).
const MAX_COMMAND: usize = 500;

/// `args` as the log has them: Python's `shlex.join`, on one line of limited length.
pub fn command_line(args: &[String]) -> String {
    let plain = |arg: &str| {
        !arg.is_empty() && arg.chars().all(|c| c.is_ascii_alphanumeric() || "_@%+=:,./-".contains(c))
    };
    let quoted = |arg: &String| match plain(arg) {
        true => arg.clone(),
        false => format!("'{}'", arg.replace('\'', r#"'"'"'"#)),
    };
    let line = args.iter().map(quoted).collect::<Vec<_>>().join(" ");
    let line = line.split_whitespace().collect::<Vec<_>>().join(" ");
    match line.char_indices().nth(MAX_COMMAND) {
        Some(_) => line.chars().take(MAX_COMMAND - 1).chain(['…']).collect(),
        None => line,
    }
}

/// The arguments in `line` of the log, the reverse of [`command_line`]; `None` if it is not complete.
///
/// It is not when a secret was taken out, or when it was too long for the log.
pub fn words(line: &str) -> Option<Vec<String>> {
    if line.contains("***") || line.ends_with('…') {
        return None;
    }
    let mut words = Vec::new();
    let mut word: Option<String> = None;
    let mut quote = None;
    for c in line.chars() {
        match quote {
            Some(open) if c == open => quote = None,
            None if c == '\'' || c == '"' => {
                quote = Some(c);
                word.get_or_insert_default();
            }
            None if c == ' ' => words.extend(word.take()),
            _ => word.get_or_insert_default().push(c),
        }
    }
    words.extend(word);
    quote.is_none().then_some(words)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::args;

    #[test]
    fn commands_are_written_as_in_the_log() {
        let args = args!["query", "--", "from \"Don't\"\n | play", "a/b.mp3", ""];
        assert_eq!(command_line(&args), r#"query -- 'from "Don'"'"'t" | play' a/b.mp3 ''"#);
        let long = command_line(&args!["x".repeat(600)]);
        assert_eq!((long.chars().count(), long.ends_with('…')), (500, true));
        assert_eq!(words(&long), None);
        let args = args!["query", "--", "from \"Don't\" | play", "a/b.mp3", ""];
        assert_eq!(words(&command_line(&args)), Some(args));
        assert_eq!(words("auth spotify --finish '***'"), None);
    }
}
