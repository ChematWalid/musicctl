//! What a run was about.

use super::line::command_line;
use crate::state::library::Playlist;
use crate::state::pipeline::quote;

/// What a run was about, as far as its command line tells.
#[derive(Debug, PartialEq)]
pub enum Subject<'a> {
    /// The name of a playlist.
    Playlist(&'a str),
    /// `Artist - Title`
    Song(String),
}

/// The song that `command` adds, or the one of `playlists` that it names.
///
/// Only what follows ` -- ` counts, not the words of the command itself, such as "mix" or "list". In a query,
/// the last one is the one that is filled.
pub fn subject<'a>(command: &str, playlists: &'a [Playlist]) -> Option<Subject<'a>> {
    let song = command.strip_prefix("add ").and_then(|rest| rest.split_once("-- '"));
    if let Some((_, song)) = song
        && song.contains(" - ")
    {
        return Some(Subject::Song(song.trim().trim_end_matches('\'').replace(r#"'"'"'"#, "'")));
    }
    let names = command.split_once(" -- ").map(|(_, names)| format!(" {names} "))?;
    let place = |list: &Playlist| {
        let argument = format!(" {} ", command_line(std::slice::from_ref(&list.name)));
        names.rfind(&argument).max(names.rfind(&quote(&list.name)))
    };
    let named = playlists.iter().filter_map(|list| Some((place(list)?, list)));
    named.max_by_key(|(place, _)| *place).map(|(_, list)| Subject::Playlist(&list.name))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_command_tells_what_it_is_about() {
        let list = |name: &str| Playlist { name: name.into(), ..Playlist::default() };
        let lists = [list("Mix"), list("Sing Along"), list("drop")];
        let about = |command| subject(command, &lists);
        assert_eq!(about("playlist drop -- Mix 3"), Some(Subject::Playlist("Mix")));
        assert_eq!(about("undo -- 'Sing Along'"), Some(Subject::Playlist("Sing Along")));
        assert_eq!(about("add --playlist=Mix -- 'A - It'\"'\"'s'"), Some(Subject::Song("A - It's".into())));
        let filled = r#"query -- 'list -- "Mix" | add -- "Sing Along"'"#;
        assert_eq!(about(filled), Some(Subject::Playlist("Sing Along")));
        assert_eq!(about("playlist drop -- Other 1"), None);
        assert_eq!(about("sync"), None);
    }
}
