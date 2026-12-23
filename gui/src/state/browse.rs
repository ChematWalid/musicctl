//! The tracks that are shown, those that are selected, and what is done with them.

use std::collections::{BTreeMap, BTreeSet, HashMap};

use cpui::Ui;

use super::library::{self, Amount, Details, Listing, Plays, Source, Track};
use super::loaded::Loaded;
use super::ordering::list_key;
use super::pipeline::{move_target, pick, pick_each, quote};
use super::queue::{Place, Queue};
use super::shared::Shared;
use super::sorting::{Order, SortKey};
use crate::args;
use crate::text::count_tracks;

pub struct Browse {
    /// What is shown; `search` and `filter` are only what is typed.
    pub source: Source,
    pub applied_filter: String,
    pub search: String,
    pub filter: String,
    /// Why the typed filter was not applied.
    pub filter_error: Option<String>,
    /// How much `source` has without the filter.
    pub whole: Amount,
    pub tracks: Loaded<Vec<Track>>,
    /// Rows, from 0.
    pub selection: BTreeSet<usize>,
    /// The row that the keyboard is on.
    pub cursor: Option<usize>,
    /// The orders that were chosen, by [`list_key`].
    pub orders: BTreeMap<String, Order>,
    pub plays: Loaded<Plays>,
    /// Rows to select once the tracks were read again, after a move.
    moved: Option<BTreeSet<usize>>,
    pub details: Loaded<Details>,
    /// File whose details are wanted.
    pub inspected: String,
}

impl Default for Browse {
    fn default() -> Self {
        Browse {
            source: Source::Library,
            applied_filter: String::new(),
            search: String::new(),
            filter: String::new(),
            filter_error: None,
            whole: Amount::default(),
            tracks: Loaded::default(),
            selection: BTreeSet::new(),
            cursor: None,
            orders: BTreeMap::new(),
            plays: Loaded::default(),
            moved: None,
            details: Loaded::default(),
            inspected: String::new(),
        }
    }
}

impl Browse {
    /// Begins with `source`, which is read once musicctl answers.
    pub fn new(source: Source, orders: BTreeMap<String, Order>) -> Browse {
        let search = if let Source::Search(words) = &source { words.clone() } else { String::new() };
        Browse { source, search, orders, ..Browse::default() }
    }

    /// Shows all of `source`: a filter belongs to the list that it was typed for.
    pub fn open(&mut self, ui: &Ui<'_>, shared: &Shared, source: Source) {
        if !matches!(source, Source::Search(_)) {
            self.search.clear();
        }
        if source == self.source {
            self.reload(ui, shared);
            return;
        }
        self.source = source;
        if matches!(self.source, Source::Search(_)) {
            self.orders.remove(&list_key(&self.source)); // another search begins with its best match
        }
        self.cursor = None;
        self.filter.clear();
        self.applied_filter.clear();
        self.filter_error = None;
        self.whole = Amount::default();
        self.tracks.clear();
        self.selection.clear();
        self.moved = None;
        self.details.clear();
        self.inspected.clear();
        self.load(ui, shared, String::new());
    }

    /// Narrows the list to what passes the typed filter.
    pub fn apply_filter(&mut self, ui: &Ui<'_>, shared: &Shared) {
        self.filter_error = None;
        self.load(ui, shared, self.filter.trim().to_owned());
    }

    /// Shows the whole list again.
    pub fn clear_filter(&mut self, ui: &Ui<'_>, shared: &Shared) {
        self.filter.clear();
        self.apply_filter(ui, shared);
    }

    fn load(&mut self, ui: &Ui<'_>, shared: &Shared, filter: String) {
        let request = self.tracks.begin();
        let (source, wanted) = (self.source.clone(), filter.clone());
        shared.call(
            ui,
            move |client| library::listing(client, &source, &wanted),
            move |model, ui, result| model.browse.receive(ui, &model.shared, request, filter, result),
        );
    }

    /// Reads what is shown again.
    pub fn reload(&mut self, ui: &Ui<'_>, shared: &Shared) {
        self.load(ui, shared, self.applied_filter.clone());
        if !self.inspected.is_empty() {
            self.inspect(ui, shared, self.inspected.clone());
        }
    }

    fn receive(
        &mut self,
        ui: &Ui<'_>,
        shared: &Shared,
        request: u64,
        filter: String,
        result: Result<Listing, String>,
    ) {
        if !self.tracks.is_latest(request) {
            return;
        }
        let before = self.tracks.value.take();
        let result = match (result, &before) {
            (Ok(listing), _) => {
                (self.applied_filter, self.whole) = (filter, listing.whole);
                Ok(listing.tracks)
            }
            // A mistake in a new filter: the list stays as it is.
            (Err(error), before) if filter != self.applied_filter => {
                self.filter_error = Some(error);
                match before {
                    Some(tracks) => Ok(tracks.clone()),
                    None => return self.load(ui, shared, self.applied_filter.clone()),
                }
            }
            (Err(error), _) => Err(error),
        };
        self.tracks.finish(request, result.into());
        self.sort();
        self.follow_songs(&before.unwrap_or_default());
    }

    /// Keeps the selection on the songs that it was on in `before`.
    fn follow_songs(&mut self, before: &[Track]) {
        let tracks = self.tracks.value.as_deref().unwrap_or_default();
        self.cursor = follow(before, tracks, &self.cursor.into_iter().collect()).first().copied();
        self.selection = match self.moved.take() {
            Some(rows) => rows.into_iter().filter(|&i| i < tracks.len()).collect(),
            None => follow(before, tracks, &self.selection),
        };
        if self.selection.is_empty() {
            self.details.clear();
            self.inspected.clear();
        }
    }

    /// Reads the tags and lyrics of `file`.
    pub fn inspect(&mut self, ui: &Ui<'_>, shared: &Shared, file: String) {
        self.inspected.clone_from(&file);
        shared.load(
            ui,
            &mut self.details,
            |model| &mut model.browse.details,
            move |c| library::show(c, &file),
        );
    }

    /// The tracks that are shown, as far as they were read.
    pub fn shown(&self) -> &[Track] {
        self.tracks.value.as_deref().unwrap_or_default()
    }

    pub fn selected(&self) -> Vec<&Track> {
        self.selection.iter().filter_map(|&i| self.shown().get(i)).collect()
    }

    /// The playlist whose order the table shows, and so can change.
    pub fn sortable(&self) -> Option<&str> {
        match &self.source {
            Source::Playlist(name) if self.applied_filter.is_empty() && self.order().key == SortKey::Own => {
                Some(name)
            }
            _ => None,
        }
    }

    /// Where "up" and "down" put the selected rows; `None` at the ends.
    pub fn gaps(&self) -> (Option<usize>, Option<usize>) {
        let count = self.shown().len();
        let first = self.selection.first().and_then(|first| first.checked_sub(1));
        let last = self.selection.last().map(|last| last + 2).filter(|&gap| gap <= count);
        (first, last)
    }

    /// Plays all that is shown.
    pub fn play_all(&self, ui: &Ui<'_>, shared: &mut Shared) {
        self.play_list(ui, shared, &[]);
    }

    /// Plays all that is shown in random order, and turns that on for the player.
    pub fn shuffle(&self, ui: &Ui<'_>, shared: &mut Shared) {
        self.play_list(ui, shared, &args!["--shuffle=on"]);
    }

    /// Plays the selected songs: several alone, one and then the rest of the list.
    pub fn play_selected(&self, ui: &Ui<'_>, shared: &mut Shared) {
        match self.selection.iter().collect::<Vec<_>>()[..] {
            [] => {}
            [&row] => self.play_from(ui, shared, row),
            _ => self.play_only(ui, shared),
        }
    }

    /// Plays the selected songs and nothing after them.
    pub fn play_only(&self, ui: &Ui<'_>, shared: &mut Shared) {
        if let Some((songs, _)) = self.selected_songs() {
            shared.play(ui, args!["query", "--", format!("{songs} | play --background")]);
        }
    }

    /// Plays the selected songs after the one in the player.
    pub fn enqueue(&self, ui: &Ui<'_>, shared: &Shared, place: Place) {
        if let Some((songs, what)) = self.selected_songs() {
            Queue::add(ui, shared, &songs, &what, place);
        }
    }

    /// The pipeline that picks the selected songs, and what to call them.
    fn selected_songs(&self) -> Option<(String, String)> {
        let selected = self.selected();
        let files: Vec<_> = selected.iter().map(|t| t.file.clone()).collect();
        let what = match selected.as_slice() {
            [] => return None, // no files would mean all tracks
            [track] => track.title.clone(),
            tracks => count_tracks(tracks.len()),
        };
        Some((pick(&self.source, &files) + &self.order().stage(), what))
    }

    /// Plays all that is shown, beginning at `row`.
    pub fn play_from(&self, ui: &Ui<'_>, shared: &mut Shared, row: usize) {
        match self.shown().get(row) {
            Some(track) if track.missing => {
                let why = format!("The file of “{}” is gone, so it cannot be played.", track.label);
                shared.error = Some(why);
            }
            Some(track) => {
                // Of a whole playlist, `play` counts every line; a pipeline has only songs that are there.
                if self.sortable().is_some() {
                    return self.play_list(ui, shared, &args!["--start", (row + 1).to_string()]);
                }
                let start = self.shown()[..=row].iter().filter(|t| !t.missing).count();
                // The file too: plays may have changed the order since it was read.
                let options = args!["--start", start.to_string(), "--song", quote(&track.file)];
                self.play_list(ui, shared, &options);
            }
            None => {}
        }
    }

    /// Plays all that is shown, with more `options` of `play`.
    fn play_list(&self, ui: &Ui<'_>, shared: &mut Shared, options: &[String]) {
        if self.shown().is_empty() {
            return;
        }
        let play = [args!["play", "--background"], options.to_vec()].concat();
        shared.play(
            ui,
            match self.sortable() {
                Some(name) => [play, args!["--", name]].concat(),
                None => {
                    let songs = pick_each(&self.source, &self.shown_files());
                    args!["query", "--", format!("{songs}{} | {}", self.order().stage(), play.join(" "))]
                }
            },
        );
    }

    /// The files that make the list, by name only where a filter is on: none stand for the whole
    /// source, which needs no long command line.
    fn shown_files(&self) -> Vec<String> {
        match self.applied_filter.is_empty() {
            true => Vec::new(),
            false => self.shown().iter().map(|t| t.file.clone()).collect(),
        }
    }

    /// Adds the selected tracks to the playlist `target`.
    pub fn add(&self, ui: &Ui<'_>, shared: &mut Shared, target: &str) {
        let files: Vec<_> = self.selected().iter().map(|t| t.file.clone()).collect();
        if files.is_empty() {
            return; // no files would mean all tracks
        }
        let pipeline = format!("{} | add -- {}", pick(&self.source, &files), quote(target));
        shared.edit(ui, target, args!["query", "--", pipeline], format!("Added to {target}"));
    }

    /// Adds the selected tracks to a playlist that the user names.
    pub fn add_to_new(&self, ui: &mut Ui<'_>, shared: &mut Shared) {
        shared.prompt(ui, "New playlist", "Name", "", "Create", |model, ui, name| {
            model.browse.add(ui, &mut model.shared, &name);
        });
    }

    /// Asks, then takes the selected entries out of the playlist.
    pub fn remove(&self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let Source::Playlist(name) = &self.source else { return };
        let tracks = self.selected();
        let what = match tracks.as_slice() {
            [] => return,
            [track] => format!("“{}”", track.label),
            tracks => count_tracks(tracks.len()),
        };
        let done = format!("Removed {what} from {name}");
        let mut args = args!["playlist", "drop", "--", name.as_str()];
        args.extend(tracks.iter().map(|t| t.index.to_string()));
        let asked: Vec<_> = tracks.iter().map(|t| (t.index, t.file.clone())).collect();
        let playlist = name.clone();
        shared.ask(
            ui,
            format!("Remove from {name}?"),
            // Starts with an English word, so that an Arabic title does not turn it right to left.
            format!("Takes {what} out of this playlist. The audio files stay in the library."),
            "Remove",
            move |model, ui| {
                // A sync may have moved other tracks to these positions while the question was open.
                let shown = model.browse.shown();
                let there = |(index, file): &(usize, String)| {
                    shown.iter().any(|t| t.index == *index && t.file == *file)
                };
                if !asked.iter().all(there) {
                    model.shared.error = Some(format!("{playlist} has changed. Nothing was removed."));
                    return;
                }
                model.browse.selection.clear();
                model.shared.edit(ui, &playlist, args, done);
            },
        );
    }

    /// Moves the selected entries before the row `gap`.
    pub fn move_selected(&mut self, ui: &Ui<'_>, shared: &mut Shared, gap: usize) {
        self.move_to_gap(ui, shared, &self.positions(), gap);
    }

    /// Moves the selected entries to a position that the user types.
    pub fn move_to_typed(&self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let first = self.selection.first().map_or(String::new(), |i| (i + 1).to_string());
        shared.prompt(ui, "Move songs", "New position", first, "Move", |model, ui, to| {
            let (browse, shared) = (&mut model.browse, &mut model.shared);
            let positions = browse.positions();
            let last = browse.shown().len() + 1 - positions.len().max(1);
            match to.parse::<usize>() {
                Ok(to) if (1..=last).contains(&to) => browse.move_to(ui, shared, &positions, to),
                _ => shared.error = Some(format!("The new position is a number from 1 to {last}.")),
            }
        });
    }

    /// Of the selected entries in the playlist, from 1.
    fn positions(&self) -> Vec<usize> {
        self.selected().iter().map(|t| t.index).collect()
    }

    /// Moves the entries at `positions` before the row `gap`.
    pub fn move_to_gap(&mut self, ui: &Ui<'_>, shared: &mut Shared, positions: &[usize], gap: usize) {
        if let Some(to) = move_target(positions, gap) {
            self.move_to(ui, shared, positions, to);
        }
    }

    fn move_to(&mut self, ui: &Ui<'_>, shared: &mut Shared, positions: &[usize], to: usize) {
        let Some(name) = self.sortable().map(str::to_owned) else { return };
        if positions.is_empty() || shared.editing {
            return;
        }
        let mut args = args!["playlist", "move", format!("--to={to}"), "--", name.as_str()];
        args.extend(positions.iter().map(ToString::to_string));
        let rows = (to - 1..to - 1 + positions.len()).collect();
        let done = format!("Moved {} in {name}", count_tracks(positions.len()));
        shared.edit_then(ui, &name, args, done, |model, _, _| model.browse.moved = Some(rows));
    }

    /// Lets a sync remove the selected tracks again.
    pub fn unpin(&self, ui: &Ui<'_>, shared: &mut Shared) {
        let Source::Playlist(name) = &self.source else { return };
        for track in self.selected().iter().filter(|t| t.pinned) {
            let done = format!("Unpinned “{}”", track.label);
            shared.act(ui, args!["unpin", "--", name.as_str(), track.file.as_str()], done);
        }
    }

    /// Whether its playlist was deleted or renamed.
    pub fn is_gone(&self, shared: &Shared) -> bool {
        match &self.source {
            Source::Playlist(name) if !shared.stale && !shared.playlists.loading => {
                let known = shared.playlists.value.as_ref();
                known.is_some_and(|playlists| playlists.iter().all(|p| p.name != *name))
            }
            _ => false,
        }
    }
}

/// The selection in `tracks` of the entries that were selected in `before`.
fn follow(before: &[Track], tracks: &[Track], selection: &BTreeSet<usize>) -> BTreeSet<usize> {
    // The same file may be there twice: the second one stays the second one.
    fn nth(tracks: &[Track]) -> Vec<(&str, usize)> {
        let mut seen = HashMap::new();
        let count = |t| {
            let n = seen.entry(t).or_insert(0);
            *n += 1;
            (t, *n)
        };
        tracks.iter().map(|t| t.file.as_str()).map(count).collect()
    }
    let before = nth(before);
    let selected: BTreeSet<_> = selection.iter().filter_map(|&i| before.get(i)).collect();
    nth(tracks).iter().enumerate().filter(|(_, t)| selected.contains(t)).map(|(i, _)| i).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    impl Browse {
        pub fn select<const N: usize>(&mut self, rows: [usize; N]) {
            self.selection = rows.into();
        }
    }

    #[test]
    fn the_selection_follows_its_entries() {
        let list = |files: &str| -> Vec<_> {
            files.chars().map(|c| Track { file: c.to_string(), ..Track::default() }).collect()
        };
        // The second "a" is selected, not the first.
        assert_eq!(follow(&list("aba"), &list("baac"), &[2].into()), [2].into());
        assert_eq!(follow(&list("abc"), &list("xc"), &[0, 2].into()), [1].into());
    }
}
