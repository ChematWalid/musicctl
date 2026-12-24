//! What a run was about.

use crate::state::library::Playlist;
use crate::state::pipeline::quote;

/// What a run was about, as far as its arguments tell.
#[derive(Debug, PartialEq)]
pub enum Subject<'a> {
    /// The name of a playlist.
    Playlist(&'a str),
    /// `Artist - Title`
    Song(String),
}

/// The song that a command with these `args` adds, or the one of `playlists` that it names.
///
/// Only what follows `--` counts, not the words of the command itself, such as "mix" or "list". In a query,
/// the last one is the one that is filled.
pub fn subject<'a>(args: &[String], playlists: &'a [Playlist]) -> Option<Subject<'a>> {
    let names = &args[args.iter().position(|arg| arg == "--")? + 1..];
    if args[0] == "add"
        && let [song] = names
        && song.contains(" - ")
    {
        return Some(Subject::Song(song.trim().to_owned()));
    }
    let place = |list: &Playlist| {
        let quoted = quote(&list.name);
        let in_one = |name: &String| if *name == list.name { Some(0) } else { name.rfind(&quoted) };
        names.iter().enumerate().filter_map(|(i, name)| Some((i, in_one(name)?))).max()
    };
    let named = playlists.iter().filter_map(|list| Some((place(list)?, list)));
    named.max_by_key(|(place, _)| *place).map(|(_, list)| Subject::Playlist(&list.name))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::args;

    #[test]
    fn a_command_tells_what_it_is_about() {
        let list = |name: &str| Playlist { name: name.into(), ..Playlist::default() };
        let lists = [list("Mix"), list("Sing Along"), list("drop")];
        let about = |args: Vec<String>| subject(&args, &lists);
        assert_eq!(about(args!["playlist", "drop", "--", "Mix", "3"]), Some(Subject::Playlist("Mix")));
        assert_eq!(about(args!["undo", "--", "Sing Along"]), Some(Subject::Playlist("Sing Along")));
        let song = args!["add", "--playlist=Mix", "--", "A - It's"];
        assert_eq!(about(song), Some(Subject::Song("A - It's".into())));
        let filled = args!["query", "--", r#"list -- "Mix" | add -- "Sing Along""#];
        assert_eq!(about(filled), Some(Subject::Playlist("Sing Along")));
        assert_eq!(about(args!["playlist", "drop", "--", "Other", "1"]), None);
        assert_eq!(about(args!["sync"]), None);
        assert_eq!(about(Vec::new()), None);
    }
}
