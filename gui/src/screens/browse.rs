//! The tracks of the library, of a playlist or of a search, and one track's details.

use std::collections::{BTreeSet, HashMap};

use cpui::{Align, IconName, TableColumn, Ui};

use super::playlists::Forms;
use crate::app::Command;
use crate::args;
use crate::components::loaded::loaded;
use crate::state::library::{self, Details, Source, Track};
use crate::state::loaded::Loaded;
use crate::state::pipeline::{move_target, pick, quote};
use crate::state::shared::Shared;
use crate::text::{clock, count_tracks};

/// Narrower windows show the details only on request.
const WIDE: f32 = 1100.0;

pub struct Browse {
    /// What the table shows; `search` and `filter` are only what is typed.
    pub source: Source,
    applied_filter: String,
    search: String,
    filter: String,
    pub focus_search: bool,
    pub tracks: Loaded<Vec<Track>>,
    selection: BTreeSet<usize>,
    /// Whether the tracks' menu was open in the last pass.
    menu: bool,
    /// Rows to select once the tracks were read again, after a move.
    moved: Option<BTreeSet<usize>>,
    details: Loaded<Details>,
    /// File whose details are wanted.
    inspected: String,
    /// Whether the details are open, if the user chose.
    pane: Option<bool>,
    pub forms: Forms,
}

impl Default for Browse {
    fn default() -> Self {
        Browse {
            source: Source::Library,
            applied_filter: String::new(),
            search: String::new(),
            filter: String::new(),
            focus_search: false,
            tracks: Loaded::default(),
            selection: BTreeSet::new(),
            menu: false,
            moved: None,
            details: Loaded::default(),
            inspected: String::new(),
            pane: None,
            forms: Forms::default(),
        }
    }
}

/// Dragged rows of a playlist.
struct Rows(Vec<usize>);

/// What the user chose to do with the selected tracks.
enum Act {
    Play,
    Add(String),
    AddToNew,
    Remove,
    /// Before this row, counted from 0.
    Move(usize),
    MoveTo,
    Unpin,
}

impl Browse {
    pub fn open(&mut self, ui: &Ui<'_>, shared: &Shared, source: Source) {
        if !matches!(source, Source::Search(_)) {
            self.search.clear();
        }
        self.source = source;
        self.applied_filter = self.filter.trim().to_owned();
        self.tracks.clear();
        self.selection.clear();
        self.moved = None;
        self.details.clear();
        self.inspected.clear();
        self.load(ui, shared);
    }

    fn load(&mut self, ui: &Ui<'_>, shared: &Shared) {
        let request = self.tracks.begin();
        let (source, filter) = (self.source.clone(), self.applied_filter.clone());
        shared.call(
            ui,
            move |client| library::tracks(client, &source, &filter),
            move |gui, _, result| gui.browse.receive(request, result),
        );
    }

    /// Reads what is shown again.
    pub fn reload(&mut self, ui: &Ui<'_>, shared: &Shared) {
        self.load(ui, shared);
        if !self.inspected.is_empty() {
            self.inspect(ui, shared, self.inspected.clone());
        }
    }

    fn receive(&mut self, request: u64, result: Result<Vec<Track>, String>) {
        let before = self.tracks.value.take().unwrap_or_default();
        self.tracks.value = Some(before.clone());
        self.tracks.finish(request, result.into());
        if self.tracks.loading {
            return; // a late answer
        }
        let tracks = self.tracks.value.as_deref().unwrap_or_default();
        self.selection = match self.moved.take() {
            Some(rows) => rows.into_iter().filter(|&i| i < tracks.len()).collect(),
            None => follow(&before, tracks, &self.selection),
        };
        if self.selection.is_empty() {
            self.details.clear();
            self.inspected.clear();
        }
    }

    fn inspect(&mut self, ui: &Ui<'_>, shared: &Shared, file: String) {
        self.inspected.clone_from(&file);
        shared.load(ui, &mut self.details, |gui| &mut gui.browse.details, move |c| library::show(c, &file));
    }

    fn selected(&self) -> Vec<&Track> {
        let tracks = self.tracks.value.as_deref().unwrap_or_default();
        self.selection.iter().filter_map(|&i| tracks.get(i)).collect()
    }

    /// The playlist whose order the table shows, and so can change.
    fn sortable(&self) -> Option<&str> {
        match &self.source {
            Source::Playlist(name) if self.applied_filter.is_empty() => Some(name),
            _ => None,
        }
    }

    fn is_wide(&self, ui: &Ui<'_>) -> bool {
        self.pane.unwrap_or(ui.window_size().0 >= WIDE)
    }

    pub fn show(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        if let Source::Playlist(name) = &self.source
            && !shared.stale
            && !shared.playlists.loading
            && shared.playlists.value.iter().flatten().all(|p| p.name != *name)
            && shared.playlists.value.is_some()
        {
            self.open(ui, shared, Source::Library); // it was deleted or renamed
        }
        self.inputs(ui, shared);
        self.toolbar(ui, shared);
        self.table(ui, shared);
    }

    fn inputs(&mut self, ui: &mut Ui<'_>, shared: &Shared) {
        ui.row().w_fill().gap(8).children(|ui| {
            let search = ui
                .text_input(&mut self.search)
                .placeholder("Search tags and lyrics")
                .aria_label("Search")
                .icon(IconName::Search)
                .clearable()
                .w_fill()
                .response();
            if std::mem::take(&mut self.focus_search) {
                ui.focus(&search);
            }
            let filter = ui
                .text_input(&mut self.filter)
                .placeholder("Filter, e.g. genre:rap plays>3")
                .aria_label("Filter")
                .clearable()
                .w_fill()
                .tooltip("Press Enter to apply. `musicctl query` lists all fields.")
                .response();
            let cleared = |typed: &str, applied: bool| typed.is_empty() && applied;
            let searching = matches!(self.source, Source::Search(_));
            if search.submitted() || (search.changed() && cleared(&self.search, searching)) {
                let words = self.search.trim();
                let source =
                    if words.is_empty() { Source::Library } else { Source::Search(words.to_owned()) };
                self.open(ui, shared, source);
            } else if filter.submitted()
                || (filter.changed() && cleared(&self.filter, !self.applied_filter.is_empty()))
            {
                self.open(ui, shared, self.source.clone());
            }
        });
    }

    fn toolbar(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let count = self.tracks.value.as_ref().map_or(0, Vec::len);
        ui.row().w_fill().gap(8).items_center().children(|ui| {
            let title = match &self.source {
                Source::Library => "Library".to_owned(),
                Source::Playlist(name) => name.clone(),
                Source::Search(words) => format!("Results for “{words}”"),
            };
            ui.title(title).truncate();
            let count = if self.tracks.loading {
                "Loading…".to_owned()
            } else if self.tracks.value.is_none() {
                String::new()
            } else if self.selection.is_empty() {
                count_tracks(count)
            } else {
                format!("{} of {count} selected", self.selection.len())
            };
            ui.text(count).muted();
            ui.spacer();
            let open = self.is_wide(ui);
            let details = ui.button(if open { "Hide details" } else { "Show details" });
            if details.icon(IconName::Info).ghost().small().clicked() {
                self.pane = Some(!open);
            }
        });
        // Wraps where the window is narrow.
        let mut act = None;
        ui.flow().w_fill().gap(8).children(|ui| {
            let play = ui.button(if self.selection.is_empty() { "Play all" } else { "Play" });
            if play.icon(IconName::Play).primary().disabled(count == 0).clicked() {
                act = Some(Act::Play);
            }
            let locked = self.selection.is_empty() || shared.editing;
            let add = ui.button("Add to…").icon(IconName::Plus).outline().disabled(locked).response();
            ui.dropdown_menu(&add).children(|ui| add_menu(ui, shared, &mut act));
            if matches!(self.source, Source::Playlist(_))
                && ui.button("Remove…").icon(IconName::Trash).outline().disabled(locked).clicked()
            {
                act = Some(Act::Remove);
            }
            if self.sortable().is_some() {
                let (up, down) = self.gaps();
                for (name, icon, gap) in
                    [("Move up", IconName::ArrowUp, up), ("Move down", IconName::ArrowDown, down)]
                {
                    let button = ui.button(name).icon(icon).icon_only().outline().tooltip(name);
                    if button.disabled(locked || gap.is_none()).clicked() {
                        act = gap.map(Act::Move);
                    }
                }
            }
            if let Source::Playlist(name) = &self.source {
                let name = name.clone();
                self.forms.playlist_menu(ui, shared, &name);
            }
        });
        if !shared.editing && self.sortable().is_some() && !self.selection.is_empty() {
            let (up, down) = self.gaps();
            for (command, gap) in [(Command::MoveUp, up), (Command::MoveDown, down)] {
                if ui.action(command) {
                    act = gap.map(Act::Move);
                }
            }
        }
        if let Some(act) = act {
            self.act(ui, shared, act);
        }
    }

    /// Where "up" and "down" put the selected rows; `None` at the ends.
    fn gaps(&self) -> (Option<usize>, Option<usize>) {
        let count = self.tracks.value.as_ref().map_or(0, Vec::len);
        let first = self.selection.first().and_then(|first| first.checked_sub(1));
        let last = self.selection.last().map(|last| last + 2).filter(|&gap| gap <= count);
        (first, last)
    }

    fn act(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, act: Act) {
        let files = || self.selected().iter().map(|t| t.file.clone()).collect::<Vec<_>>();
        match act {
            Act::Play => self.play(ui, shared, &files()),
            Act::Add(target) => self.add(ui, shared, &target),
            Act::AddToNew => {
                shared.prompt(ui, "New playlist", "Name", "", "Create", |gui, ui, name| {
                    gui.browse.add(ui, &mut gui.shared, &name);
                });
            }
            Act::Remove => self.remove(ui, shared),
            Act::Move(gap) => {
                let positions: Vec<_> = self.selected().iter().map(|t| t.index).collect();
                self.move_to_gap(ui, shared, &positions, gap);
            }
            Act::MoveTo => {
                let first = self.selection.first().map_or(String::new(), |i| (i + 1).to_string());
                shared.prompt(ui, "Move tracks", "New position", first, "Move", |gui, ui, to| {
                    let (browse, shared) = (&mut gui.browse, &mut gui.shared);
                    let positions: Vec<_> = browse.selected().iter().map(|t| t.index).collect();
                    let last = browse.tracks.value.as_ref().map_or(0, Vec::len) + 1 - positions.len().max(1);
                    match to.parse::<usize>() {
                        Ok(to) if (1..=last).contains(&to) => browse.move_to(ui, shared, &positions, to),
                        _ => shared.error = Some(format!("The new position is a number from 1 to {last}.")),
                    }
                });
            }
            Act::Unpin => {
                let Source::Playlist(name) = &self.source else { return };
                for track in self.selected().iter().filter(|t| t.pinned) {
                    let done = format!("Unpinned “{}”", track.label);
                    shared.act(ui, args!["unpin", "--", name.as_str(), track.file.as_str()], done);
                }
            }
        }
    }

    /// Plays `files` of what is shown, in its order; all of it when there are none.
    fn play(&self, ui: &Ui<'_>, shared: &mut Shared, files: &[String]) {
        let shown = self.tracks.value.as_deref().unwrap_or_default();
        let everything = files.is_empty() || files.len() == shown.len();
        // No files stand for the whole source, which needs no long command line.
        let files = match everything {
            true if self.applied_filter.is_empty() => Vec::new(),
            true => shown.iter().map(|t| t.file.clone()).collect(),
            false => files.to_vec(),
        };
        if !shown.is_empty() {
            let pipeline = format!("{} | play --background", pick(&self.source, &files));
            shared.play(ui, args!["query", "--", pipeline]);
        }
    }

    fn add(&self, ui: &Ui<'_>, shared: &mut Shared, target: &str) {
        let files: Vec<_> = self.selected().iter().map(|t| t.file.clone()).collect();
        if files.is_empty() {
            return; // no files would mean all tracks
        }
        let pipeline = format!("{} | add -- {}", pick(&self.source, &files), quote(target));
        shared.edit(ui, target, args!["query", "--", pipeline], format!("Added to {target}"));
    }

    fn remove(&self, ui: &mut Ui<'_>, shared: &mut Shared) {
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
            move |gui, ui| {
                // A sync may have moved other tracks to these positions while the question was open.
                let shown = gui.browse.tracks.value.as_deref().unwrap_or_default();
                let there = |(index, file): &(usize, String)| {
                    shown.iter().any(|t| t.index == *index && t.file == *file)
                };
                if !asked.iter().all(there) {
                    gui.shared.error = Some(format!("{playlist} has changed. Nothing was removed."));
                    return;
                }
                gui.browse.selection.clear();
                gui.shared.edit(ui, &playlist, args, done);
            },
        );
    }

    fn move_to_gap(&mut self, ui: &Ui<'_>, shared: &mut Shared, positions: &[usize], gap: usize) {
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
        shared.edit_then(ui, &name, args, done, |gui, _, _| gui.browse.moved = Some(rows));
    }

    fn table(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let tracks = self.tracks.value.as_deref().unwrap_or_default();
        if tracks.is_empty() {
            if self.tracks.error.is_some() {
                loaded(ui, &self.tracks, |_, _| {});
            } else if self.tracks.loading || self.tracks.is_new() {
                ui.empty("Loading…").children(|ui| {
                    ui.spinner();
                });
            } else if !self.applied_filter.is_empty() {
                ui.empty("No tracks").icon(IconName::Music).description("Nothing passes the filter.");
            } else if matches!(self.source, Source::Playlist(_)) {
                let hint = "Select tracks in the library, then “Add to…”.";
                ui.empty("This playlist is empty").icon(IconName::Music).description(hint);
            } else {
                ui.empty("No tracks").icon(IconName::Music);
            }
            return;
        }
        let matches = matches!(self.source, Source::Search(_));
        let numbered = matches!(self.source, Source::Playlist(_));
        let sortable = self.sortable().is_some() && !shared.editing;
        let mut columns = Vec::new();
        if sortable {
            columns.push(TableColumn::new("").w(24));
        }
        if numbered {
            columns.push(TableColumn::new("#").w(44).align(Align::End));
        }
        columns.extend([TableColumn::new("Title").w_fill(), TableColumn::new("Artist").w_fill()]);
        if matches {
            columns.push(TableColumn::new("Lyrics").w_fill());
        }
        columns.push(TableColumn::new("Length").w(80).align(Align::End));
        let selection = self.selection.clone();
        // Cells that take drops also take clicks, so that a click would not select their row.
        let droppable = sortable && ui.is_dragging();
        let mut dropped = None;
        // Each source has its own scroll position and focus.
        let table = ui.key(format!("{:?}", self.source), |ui| {
            ui.table(&columns, tracks.len()).selection(&mut self.selection).h_fill().show(|row, i| {
                let track = &tracks[i];
                if sortable {
                    row.cell(|ui| {
                        let grip = ui
                            .button(format_args!("Drag {}", track.title))
                            .icon(IconName::GripVertical)
                            .icon_only()
                            .ghost()
                            .small()
                            .tooltip("Drag to move")
                            .response();
                        ui.drag_source(&grip, || {
                            let rows = if selection.contains(&i) { &selection } else { &[i].into() };
                            Rows(rows.iter().map(|&row| tracks[row].index).collect())
                        });
                    });
                }
                if numbered {
                    let pinned = if track.pinned { "• " } else { "" };
                    row.text(format_args!("{pinned}{}", track.index)).muted();
                }
                for (text, muted) in [(&track.title, false), (&track.artist, false), (&track.line, true)] {
                    if muted && !matches {
                        continue;
                    }
                    if !droppable {
                        let cell = row.text(text).truncate();
                        if muted {
                            cell.muted();
                        }
                        continue;
                    }
                    row.cell(|ui| {
                        if let Some(gap) = drop_cell(ui, text, i) {
                            dropped = Some(gap);
                        }
                    });
                }
                row.text(clock(f64::from(track.duration))).muted();
            })
        });
        ui.drag_preview(|ui| {
            let count = ui.drag_payload::<Rows>().map_or(0, |rows| rows.0.len());
            ui.text(format_args!("Move {}", count_tracks(count)));
        });
        // The table also gets the keys of its open menu, which is about the rows selected so far.
        let input = ui.input();
        let menu = std::mem::take(&mut self.menu) && !input.pressed && !input.secondary;
        if menu {
            self.selection = selection;
        }
        if let Some(i) = table.activated().filter(|_| !menu) {
            // From here on, so that "Next" has somewhere to go.
            let files: Vec<_> = tracks[i..].iter().map(|t| t.file.clone()).collect();
            self.play(ui, shared, &files);
        }
        if table.changed()
            && !menu
            && let [track] = self.selected().as_slice()
        {
            let file = track.file.clone();
            self.inspect(ui, shared, file);
        }
        if let Some((Rows(positions), gap)) = dropped {
            self.move_to_gap(ui, shared, &positions, gap);
        }
        let (mut act, mut open) = (None, false);
        ui.context_menu(&table.response()).children(|ui| {
            open = true;
            self.track_menu(ui, shared, &mut act);
        });
        self.menu = open;
        if let Some(act) = act {
            self.act(ui, shared, act);
        }
    }

    fn track_menu(&self, ui: &mut Ui<'_>, shared: &Shared, act: &mut Option<Act>) {
        let tracks = self.selected();
        let locked = tracks.is_empty() || shared.editing;
        if ui.menu_item("Play").icon(IconName::Play).disabled(tracks.is_empty()).clicked() {
            *act = Some(Act::Play);
        }
        ui.submenu("Add to").icon(IconName::Plus).disabled(locked).children(|ui| add_menu(ui, shared, act));
        if !matches!(self.source, Source::Playlist(_)) {
            return;
        }
        if self.sortable().is_some() {
            ui.menu_separator();
            let count = self.tracks.value.as_ref().map_or(0, Vec::len);
            let (up, down) = self.gaps();
            for (name, gap, command) in [
                ("Move to the start", Some(0), None),
                ("Move up", up, Some(Command::MoveUp)),
                ("Move down", down, Some(Command::MoveDown)),
                ("Move to the end", Some(count), None),
            ] {
                let mut item = ui.menu_item(name).disabled(locked || gap.is_none());
                if let Some(keys) = command.and_then(|c| crate::app::keymap().keys(c).next()) {
                    item = item.shortcut(keys);
                }
                if item.clicked() {
                    *act = gap.map(Act::Move);
                }
            }
            if ui.menu_item("Move to position…").disabled(locked).clicked() {
                *act = Some(Act::MoveTo);
            }
        }
        ui.menu_separator();
        if tracks.iter().any(|t| t.pinned) && ui.menu_item("Unpin").icon(IconName::PinOff).clicked() {
            *act = Some(Act::Unpin);
        }
        if ui.menu_item("Remove…").icon(IconName::Trash).danger().disabled(locked).clicked() {
            *act = Some(Act::Remove);
        }
    }

    pub fn details_pane(&self, ui: &mut Ui<'_>) {
        if !self.is_wide(ui) {
            return;
        }
        ui.vertical_separator();
        let width = if ui.window_size().0 < WIDE { 260 } else { 320 };
        ui.column().w(width).h_fill().children(|ui| {
            if self.details.value.is_none() && self.details.error.is_none() {
                if self.inspected.is_empty() {
                    ui.empty("Select a track").description("Its tags and lyrics appear here.");
                } else {
                    ui.empty("Loading…");
                }
                return;
            }
            ui.key(&self.inspected, |ui| {
                ui.scroll().fill().p(16).gap(12).children(|ui| match &self.details.value {
                    Some(track) => details(ui, track),
                    None => loaded(ui, &self.details, |_, _| {}),
                });
            });
        });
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

/// Text that dragged rows can be dropped on; returns them and the gap they go to.
fn drop_cell(ui: &mut Ui<'_>, text: &str, row: usize) -> Option<(Rows, usize)> {
    // The target needs the cell's response, which its contents depend on: use the last frame's.
    let side = ui.local("side", || None::<bool>);
    let accent = ui.theme().accent;
    let ((), cell) = ui.stack().fill().children_with_response(|ui| {
        ui.row().fill().items_center().children(|ui| {
            ui.text(text).truncate();
        });
        if let Some(after) = side {
            ui.column().fill().when(after, |c| c.justify_end()).children(|ui| {
                ui.column().w_fill().h(2).bg(accent).children(|_| {});
            });
        }
    });
    let mut target = ui.drop_target::<Rows>(&cell);
    let after = target.pointer_relative().map(|(_, y)| y > 0.5);
    let dropped = target.drop();
    if after != side {
        ui.local_mut("side", || None, |side| *side = after);
        ui.request_repaint();
    }
    Some((dropped?, row + usize::from(after.or(side).unwrap_or(false))))
}

fn add_menu(ui: &mut Ui<'_>, shared: &Shared, act: &mut Option<Act>) {
    if ui.menu_item("New playlist…").icon(IconName::Plus).clicked() {
        *act = Some(Act::AddToNew);
    }
    ui.menu_separator();
    for name in shared.playlist_names() {
        if ui.key(&name, |ui| ui.menu_item(&name).clicked()) {
            *act = Some(Act::Add(name));
        }
    }
}

fn details(ui: &mut Ui<'_>, track: &Details) {
    ui.title(&track.title).w_fill().selectable();
    ui.text(&track.artist).muted().w_fill().selectable();
    ui.description_list().children(|list| {
        let year = if track.year == 0 { String::new() } else { track.year.to_string() };
        for (label, value) in [
            ("Album", &track.album),
            ("Genre", &track.genre),
            ("Year", &year),
            ("Length", &track.length),
            ("Plays", &track.plays.to_string()),
            ("Playlists", &track.playlists.join(", ")),
            ("File", &track.file),
        ] {
            if !value.is_empty() {
                list.item(label).text(value);
            }
        }
    });
    ui.separator();
    if track.lyrics.is_empty() {
        ui.text("No lyrics").muted();
    }
    // One text per line: each is aligned by its own direction.
    ui.column().w_fill().gap(4).children(|ui| {
        for line in track.lyrics.lines() {
            ui.text(line).w_fill().selectable();
        }
    });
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
