//! Values as people read them.

use serde_json::Value;

pub fn count_tracks(count: usize) -> String {
    format!("{count} track{}", if count == 1 { "" } else { "s" })
}

/// Minutes and seconds.
pub fn clock(seconds: f64) -> String {
    let seconds = seconds.max(0.0) as u64;
    match seconds / 3600 {
        0 => format!("{}:{:02}", seconds / 60, seconds % 60),
        hours => format!("{hours}:{:02}:{:02}", seconds / 60 % 60, seconds % 60),
    }
}

/// A value that fits in a line; `None` for lists, objects and nothing.
pub fn scalar(value: &Value) -> Option<String> {
    match value {
        Value::Bool(yes) => Some(if *yes { "Yes" } else { "No" }.into()),
        Value::Number(n) => Some(n.to_string()),
        Value::String(text) if text.is_empty() => None,
        Value::String(text) => Some(text.clone()),
        _ => None,
    }
}

/// `failed_downloads` as "Failed downloads". Names of playlists and files stay as they are.
pub fn words(key: &str) -> String {
    match key {
        "total_mib" => return "Size in MiB".into(),
        "tracks_dir" => return "Folder".into(),
        "unique_tracks" => return "Tracks".into(),
        "history_source" => return "Plays recorded by".into(),
        "current" => return "Days in a row, now".into(),
        "longest" => return "Most days in a row".into(),
        "longest_from" => return "Most days, from".into(),
        "longest_to" => return "Most days, to".into(),
        _ => {}
    }
    if !key.chars().all(|c| c.is_ascii_lowercase() || c == '_') {
        return key.to_owned();
    }
    let text = key.replace('_', " ");
    let mut chars = text.chars();
    chars.next().map_or(String::new(), |first| first.to_ascii_uppercase().to_string() + chars.as_str())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn clocks() {
        assert_eq!(
            (clock(65.9), clock(3_605.0), clock(-1.0)),
            ("1:05".into(), "1:00:05".into(), "0:00".into())
        );
    }

    #[test]
    fn keys_become_words() {
        assert_eq!(words("failed_downloads"), "Failed downloads");
        assert_eq!(words("total_mib"), "Size in MiB");
        assert_eq!(words("My_Mix"), "My_Mix");
    }
}
