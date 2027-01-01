//! The rows of what plays next: its songs by their turn, under headings.

use crate::state::client::Repeat;
use crate::state::queue::QueueTrack;

/// The heading of the song that plays, and the song.
pub const NOW_ROWS: usize = 2;

#[derive(Debug, PartialEq)]
pub enum Row {
    Heading(String),
    /// Its place in the player's list, from 0.
    Song(usize),
}

/// The song that plays, at `current`, and those that come.
pub fn rows(tracks: &[QueueTrack], current: usize, repeat: Option<Repeat>) -> Vec<Row> {
    let now = if repeat == Some(Repeat::One) { "Now, again and again" } else { "Now" };
    let mut rows = vec![Row::Heading(now.into()), Row::Song(current)];
    let mut coming: Vec<_> = (0..tracks.len()).filter(|&i| tracks[i].turn > Some(0)).collect();
    coming.sort_by_key(|&i| tracks[i].turn);
    let mut last = None;
    for i in coming {
        let heading = heading(&tracks[i], i < current);
        if last.as_ref() != Some(&heading) {
            rows.push(Row::Heading(heading.clone()));
            last = Some(heading);
        }
        rows.push(Row::Song(i));
    }
    rows
}

fn heading(track: &QueueTrack, again: bool) -> String {
    match (again, track.added, track.source.as_str()) {
        (true, ..) => "Then from the start".into(),
        (_, true, _) => "Next in the queue".into(),
        (_, _, "") => "Next".into(),
        (_, _, source) => format!("Next from “{source}”"),
    }
}

/// The song in row `at`. A heading is passed over, away from the row `before`.
pub fn song_at(rows: &[Row], at: usize, before: Option<usize>) -> Option<usize> {
    let up = at > 0 && before.is_some_and(|before| before > at);
    let beside = if up { at - 1 } else { at + 1 };
    [at, beside].into_iter().find_map(|at| match rows.get(at) {
        Some(Row::Song(i)) => Some(*i),
        _ => None,
    })
}

/// The gap between rows for a song that is let go on the row `over`, nearest to `gap`. A heading takes none, and nothing
/// goes before the song that plays.
pub fn gap_for(rows: &[Row], over: Option<usize>, gap: usize) -> Option<usize> {
    let on_heading = over.is_some_and(|at| matches!(rows[at], Row::Heading(_)));
    (!on_heading).then_some(gap.max(NOW_ROWS))
}

/// The place in the player's list, from 0, that the gap before row `gap` stands for.
pub fn place_of(rows: &[Row], gap: usize) -> Option<usize> {
    match (rows.get(gap.checked_sub(1)?), rows.get(gap)) {
        (Some(Row::Song(before)), _) => Some(before + 1),
        (_, Some(Row::Song(after))) => Some(*after),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn list(turns: [Option<usize>; 4], repeat: Repeat) -> Vec<String> {
        let track = |(i, turn): (usize, Option<usize>)| QueueTrack {
            title: format!("{}", i + 1),
            turn,
            added: turn == Some(1),
            source: "Gym".into(),
            ..QueueTrack::default()
        };
        let tracks: Vec<_> = turns.into_iter().enumerate().map(track).collect();
        let current = turns.iter().position(|turn| *turn == Some(0)).unwrap();
        let text = |row| match row {
            Row::Heading(text) => text,
            Row::Song(i) => tracks[i].title.clone(),
        };
        rows(&tracks, current, Some(repeat)).into_iter().map(text).collect()
    }

    #[test]
    fn the_songs_are_in_the_order_in_which_they_play() {
        let queue = ["Now", "2", "Next in the queue", "3", "Next from “Gym”", "4"];
        assert_eq!(list([None, Some(0), Some(1), Some(2)], Repeat::Off), queue);
        let again = list([Some(3), Some(0), Some(1), Some(2)], Repeat::All);
        assert_eq!(again, [&queue[..], &["Then from the start", "1"]].concat());
        assert_eq!(list([None, None, None, Some(0)], Repeat::One), ["Now, again and again", "4"]);
    }

    #[test]
    fn a_song_goes_behind_the_one_before_it_also_where_the_list_starts_again() {
        let heading = || Row::Heading(String::new());
        let rows = [heading(), Row::Song(2), heading(), Row::Song(3), heading(), Row::Song(0), Row::Song(1)];
        let place = |over, gap| gap_for(&rows, over, gap).and_then(|gap| place_of(&rows, gap));
        assert_eq!([place(Some(1), 1), place(Some(1), 2)], [Some(3); 2], "on the one that plays");
        assert_eq!([place(Some(3), 3), place(Some(3), 4)], [Some(3), Some(4)]);
        assert_eq!([place(Some(5), 5), place(Some(5), 6), place(None, 7)], [Some(0), Some(1), Some(2)]);
        assert_eq!([place(Some(0), 0), place(Some(2), 3), place(Some(4), 4)], [None; 3], "on a heading");
    }

    #[test]
    fn the_arrows_pass_over_a_heading() {
        let rows = [Row::Heading("Now".into()), Row::Song(0), Row::Heading("Next".into()), Row::Song(1)];
        assert_eq!(song_at(&rows, 2, Some(1)), Some(1));
        assert_eq!(song_at(&rows, 2, Some(3)), Some(0));
        assert_eq!(song_at(&rows, 0, Some(1)), Some(0));
    }
}
