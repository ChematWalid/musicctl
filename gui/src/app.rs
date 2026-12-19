//! The window: playlists on the left, tracks in the middle, one track's details on the right.

use std::collections::BTreeSet;
use std::sync::Arc;
use std::sync::mpsc::{Receiver, Sender, channel};

use cpui::{Align, App, Bitmap, IconName, Options, TableColumn, Ui};

use crate::client::{Client, Details, Playlist, Source, Track};

const REMOVE_DIALOG: &str = "remove";

pub fn options() -> Options {
    // `assets/musicctl-gui.svg` at 128 px. On Wayland the icon comes from the menu entry instead.
    let icon = Bitmap::from_png(include_bytes!("../assets/icon.png")).expect("icon.png is a valid PNG");
    Options::new("musicctl").app_id("musicctl-gui").icon(icon).size(1200, 760).min_size(900, 480)
}

/// The result of a call made on another thread.
enum Message {
    Playlists(Result<Vec<Playlist>, String>),
    /// Tracks for the request with this number.
    Tracks(u64, Result<Vec<Track>, String>),
    Details(String, Result<Details, String>),
    /// A playlist was changed.
    Edited(Result<String, String>),
    /// The player of the request with this number exited.
    Played(u64, Result<(), String>),
    Stopped(Result<(), String>),
}

pub struct Gui {
    client: Arc<dyn Client>,
    sender: Sender<Message>,
    inbox: Receiver<Message>,
    started: bool,

    playlists: Vec<Playlist>,
    /// What the table shows; `search` and `filter` are only what is typed.
    source: Source,
    applied_filter: String,
    search: String,
    filter: String,
    tracks: Vec<Track>,
    selection: BTreeSet<usize>,
    details: Option<Details>,
    /// File whose details are wanted.
    inspected: String,

    /// Number of the latest request for tracks; answers to earlier ones are dropped.
    request: u64,
    loading: bool,
    editing: bool,
    playing: Option<u64>,
    plays: u64,
    /// The playlist and tracks the removal dialog asks about.
    removal: Option<(String, Vec<Track>)>,
    error: Option<String>,
}

impl Gui {
    pub fn new(client: Arc<dyn Client>) -> Gui {
        let (sender, inbox) = channel();
        Gui {
            client,
            sender,
            inbox,
            started: false,
            playlists: Vec::new(),
            source: Source::Library,
            applied_filter: String::new(),
            search: String::new(),
            filter: String::new(),
            tracks: Vec::new(),
            selection: BTreeSet::new(),
            details: None,
            inspected: String::new(),
            request: 0,
            loading: false,
            editing: false,
            playing: None,
            plays: 0,
            removal: None,
            error: None,
        }
    }

    /// Runs `job` on another thread; its message arrives in a later frame.
    fn spawn(&self, ui: &Ui<'_>, job: impl FnOnce(&dyn Client) -> Message + Send + 'static) {
        let (client, sender, waker) = (self.client.clone(), self.sender.clone(), ui.waker());
        std::thread::spawn(move || {
            // Sending fails only when the window is gone.
            let _ = sender.send(job(&*client));
            waker.wake();
        });
    }

    fn load_playlists(&self, ui: &Ui<'_>) {
        self.spawn(ui, |client| Message::Playlists(client.playlists()));
    }

    fn load_tracks(&mut self, ui: &Ui<'_>) {
        self.request += 1;
        self.loading = true;
        let (id, source, filter) = (self.request, self.source.clone(), self.applied_filter.clone());
        self.spawn(ui, move |client| Message::Tracks(id, client.tracks(&source, &filter)));
    }

    /// Shows other tracks: those of `source` that pass the typed filter.
    fn open(&mut self, ui: &Ui<'_>, source: Source) {
        if !matches!(source, Source::Search(_)) {
            self.search.clear();
        }
        self.source = source;
        self.applied_filter = self.filter.trim().to_owned();
        self.tracks.clear();
        self.selection.clear();
        self.details = None;
        self.inspected.clear();
        self.error = None;
        self.load_tracks(ui);
    }

    fn inspect(&mut self, ui: &Ui<'_>, file: String) {
        self.inspected.clone_from(&file);
        self.spawn(ui, move |client| {
            let details = client.show(&file);
            Message::Details(file, details)
        });
    }

    fn selected(&self) -> Vec<Track> {
        self.selection.iter().filter_map(|&i| self.tracks.get(i)).cloned().collect()
    }

    fn play(&mut self, ui: &Ui<'_>, tracks: &[Track]) {
        // No files stand for the whole source, which needs no long command line.
        let everything = self.applied_filter.is_empty() && tracks.len() == self.tracks.len();
        let files: Vec<_> =
            if everything { Vec::new() } else { tracks.iter().map(|t| t.file.clone()).collect() };
        self.plays += 1;
        self.playing = Some(self.plays);
        let (id, source) = (self.plays, self.source.clone());
        self.spawn(ui, move |client| Message::Played(id, client.play(&source, &files)));
    }

    fn edit(
        &mut self,
        ui: &Ui<'_>,
        job: impl FnOnce(&dyn Client) -> Result<String, String> + Send + 'static,
    ) {
        self.editing = true;
        self.spawn(ui, |client| Message::Edited(job(client)));
    }

    fn receive(&mut self, ui: &mut Ui<'_>, message: Message) {
        let failed = match message {
            Message::Playlists(Ok(playlists)) => {
                self.playlists = playlists;
                None
            }
            Message::Tracks(id, _) if id != self.request => None,
            Message::Tracks(_, result) => {
                self.loading = false;
                // Rows may have moved: select the same tracks, not the same rows.
                let selected: BTreeSet<_> = self.selected().into_iter().map(|t| t.file).collect();
                let (tracks, error) = match result {
                    Ok(tracks) => (tracks, None),
                    Err(error) => (Vec::new(), Some(error)),
                };
                self.tracks = tracks;
                self.selection =
                    (0..self.tracks.len()).filter(|&i| selected.contains(&self.tracks[i].file)).collect();
                error
            }
            Message::Details(file, _) if file != self.inspected => None,
            Message::Details(_, Ok(details)) => {
                self.details = Some(details);
                None
            }
            Message::Edited(result) => {
                self.editing = false;
                // Also after an error: part of the change may have been made.
                self.load_playlists(ui);
                self.load_tracks(ui);
                if !self.inspected.is_empty() {
                    self.inspect(ui, self.inspected.clone());
                }
                result.map(|summary| ui.toast(summary).success()).err()
            }
            Message::Played(id, result) if self.playing == Some(id) => {
                self.playing = None;
                result.err()
            }
            Message::Played(..) => None,
            Message::Playlists(Err(e)) | Message::Details(_, Err(e)) => Some(e),
            Message::Stopped(result) => result.err(),
        };
        if failed.is_some() {
            self.error = failed;
        }
    }

    fn sidebar(&mut self, ui: &mut Ui<'_>) {
        let mut source = self.source.clone();
        ui.scroll().w(220).h_fill().p(12).gap(2).bg_surface().children(|ui| {
            ui.sidebar_item(&mut source, Source::Library, "Library").icon(IconName::Music);
            ui.sidebar_label("Playlists");
            for playlist in &self.playlists {
                ui.key(&playlist.name, |ui| {
                    ui.sidebar_item(&mut source, Source::Playlist(playlist.name.clone()), &playlist.name)
                        .badge(playlist.tracks);
                });
            }
        });
        if source != self.source {
            self.open(ui, source);
        }
    }

    fn inputs(&mut self, ui: &mut Ui<'_>) {
        ui.row().w_fill().gap(8).children(|ui| {
            let search = ui
                .text_input(&mut self.search)
                .placeholder("Search tags and lyrics")
                .aria_label("Search")
                .w_fill()
                .submitted();
            let filter = ui
                .text_input(&mut self.filter)
                .placeholder("Filter, e.g. genre:rap plays>3")
                .aria_label("Filter")
                .w_fill()
                .tooltip("Press Enter to apply. `musicctl query` lists all fields.")
                .submitted();
            if search {
                let words = self.search.trim();
                let source =
                    if words.is_empty() { Source::Library } else { Source::Search(words.to_owned()) };
                self.open(ui, source);
            } else if filter {
                self.open(ui, self.source.clone());
            }
        });
    }

    fn toolbar(&mut self, ui: &mut Ui<'_>) {
        ui.row().w_fill().gap(8).items_center().children(|ui| {
            let title = match &self.source {
                Source::Library => "Library".to_owned(),
                Source::Playlist(name) => name.clone(),
                Source::Search(words) => format!("Results for “{words}”"),
            };
            ui.title(title).truncate();
            let count = if self.loading {
                "Loading…".to_owned()
            } else if self.selection.is_empty() {
                count_tracks(self.tracks.len())
            } else {
                format!("{} of {} selected", self.selection.len(), self.tracks.len())
            };
            ui.text(count).muted();
        });
        // Wraps where the window is narrow.
        ui.flow().w_fill().gap(8).children(|ui| {
            let play = ui.button(if self.selection.is_empty() { "Play all" } else { "Play" });
            if play.icon(IconName::Play).primary().disabled(self.tracks.is_empty()).clicked() {
                let tracks = if self.selection.is_empty() { self.tracks.clone() } else { self.selected() };
                self.play(ui, &tracks);
            }
            if self.playing.is_some() && ui.button("Stop").icon(IconName::Stop).outline().clicked() {
                self.playing = None;
                self.spawn(ui, |client| Message::Stopped(client.stop()));
            }
            let locked = self.selection.is_empty() || self.editing;
            let add = ui
                .button("Add to…")
                .icon(IconName::Plus)
                .outline()
                .disabled(locked || self.playlists.is_empty())
                .response();
            let mut target = None;
            ui.dropdown_menu(&add).children(|ui| {
                for playlist in &self.playlists {
                    if ui.key(&playlist.name, |ui| ui.menu_item(&playlist.name).clicked()) {
                        target = Some(playlist.name.clone());
                    }
                }
            });
            if let Some(playlist) = target {
                let tracks = self.selected();
                self.edit(ui, move |client| client.add(&playlist, &tracks));
            }
            if let Source::Playlist(name) = &self.source
                && ui.button("Remove…").icon(IconName::Trash).outline().disabled(locked).clicked()
            {
                self.removal = Some((name.clone(), self.selected()));
                ui.open_dialog(REMOVE_DIALOG);
            }
        });
    }

    fn confirm_removal(&mut self, ui: &mut Ui<'_>) {
        let Some((playlist, tracks)) = &self.removal else {
            return;
        };
        let what = match tracks.as_slice() {
            [track] => format!("“{}”", track.label),
            tracks => count_tracks(tracks.len()),
        };
        let confirmed = ui
            .alert_dialog(REMOVE_DIALOG, format_args!("Remove from {playlist}?"))
            // Starts with an English word, so that an Arabic title does not turn it right to left.
            .description(format_args!(
                "Takes {what} out of this playlist. The audio files stay in the library."
            ))
            .confirm("Remove")
            .danger()
            .confirmed();
        if confirmed && let Some((playlist, tracks)) = self.removal.take() {
            self.edit(ui, move |client| client.remove(&playlist, &tracks));
        }
    }

    fn table(&mut self, ui: &mut Ui<'_>) {
        if self.tracks.is_empty() {
            if self.loading {
                ui.empty("Loading…");
            } else if self.error.is_none() {
                ui.empty("No tracks").icon(IconName::Music);
            }
            return;
        }
        let matches = matches!(self.source, Source::Search(_));
        let mut columns = vec![
            TableColumn::new("Title").w_fill(),
            TableColumn::new("Artist").w_fill(),
            TableColumn::new("Length").w(80).align(Align::End),
        ];
        if matches {
            columns.insert(2, TableColumn::new("Lyrics").w_fill());
        }
        // Each source has its own scroll position and focus.
        let table = ui.key(format!("{:?}", self.source), |ui| {
            ui.table(&columns, self.tracks.len()).selection(&mut self.selection).h_fill().show(|row, i| {
                let track = &self.tracks[i];
                row.text(&track.title).truncate();
                row.text(&track.artist).truncate();
                if matches {
                    row.text(&track.line).muted().truncate();
                }
                row.text(format_args!("{}:{:02}", track.duration / 60, track.duration % 60)).muted();
            })
        });
        if let Some(track) = table.activated().and_then(|i| self.tracks.get(i)).cloned() {
            self.play(ui, &[track]);
        }
        if table.changed()
            && let [track] = self.selected().as_slice()
        {
            self.inspect(ui, track.file.clone());
        }
    }

    fn details(&self, ui: &mut Ui<'_>) {
        let Some(track) = &self.details else {
            ui.empty("Select a track").description("Its tags and lyrics appear here.");
            return;
        };
        ui.key(&track.file, |ui| {
            ui.scroll().fill().p(16).gap(12).children(|ui| {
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
            });
        });
    }
}

fn count_tracks(count: usize) -> String {
    format!("{count} track{}", if count == 1 { "" } else { "s" })
}

impl App for Gui {
    fn ui(&mut self, ui: &mut Ui<'_>) {
        if !self.started {
            self.started = true;
            self.load_playlists(ui);
            self.load_tracks(ui);
        }
        while let Ok(message) = self.inbox.try_recv() {
            self.receive(ui, message);
        }
        ui.row().fill().children(|ui| {
            self.sidebar(ui);
            ui.vertical_separator();
            ui.column().fill().p(16).gap(12).children(|ui| {
                self.inputs(ui);
                self.toolbar(ui);
                if let Some(error) = &self.error
                    && ui.alert(error).danger().closable().closed()
                {
                    self.error = None;
                }
                self.table(ui);
            });
            ui.vertical_separator();
            ui.column().w(320).h_fill().children(|ui| self.details(ui));
        });
        self.confirm_removal(ui);
    }
}

#[cfg(test)]
mod tests {
    use std::sync::Mutex;
    use std::time::Duration;

    use cpui_test::{Harness, Role};

    use super::*;

    /// One playlist with two tracks; records the changes it is asked to make.
    #[derive(Default)]
    struct Fake {
        calls: Mutex<Vec<String>>,
    }

    fn track(title: &str) -> Track {
        Track {
            label: format!("A - {title}"),
            artist: "A".into(),
            title: title.into(),
            file: format!("{title}.mp3"),
            duration: 60,
            line: String::new(),
        }
    }

    impl Client for Fake {
        fn playlists(&self) -> Result<Vec<Playlist>, String> {
            Ok(vec![Playlist { name: "Mix".into(), tracks: 2 }])
        }
        fn tracks(&self, _: &Source, filter: &str) -> Result<Vec<Track>, String> {
            if filter == "bad" { Err("Bad filter".into()) } else { Ok(vec![track("One"), track("Two")]) }
        }
        fn show(&self, _: &str) -> Result<Details, String> {
            Err("No details".into())
        }
        fn add(&self, _: &str, _: &[Track]) -> Result<String, String> {
            unreachable!()
        }
        fn remove(&self, playlist: &str, tracks: &[Track]) -> Result<String, String> {
            let files: Vec<_> = tracks.iter().map(|t| t.file.as_str()).collect();
            self.calls.lock().unwrap().push(format!("{playlist}: {}", files.join(" ")));
            Ok("Removed".into())
        }
        fn play(&self, _: &Source, _: &[String]) -> Result<(), String> {
            unreachable!()
        }
        fn stop(&self) -> Result<(), String> {
            Ok(())
        }
    }

    fn wait(harness: &mut Harness<Gui>, done: impl Fn(&Gui) -> bool) {
        for _ in 0..500 {
            harness.frame();
            if done(&harness.app) {
                harness.frame();
                return;
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        panic!("timed out");
    }

    fn start() -> (Arc<Fake>, Harness<Gui>) {
        let client = Arc::new(Fake::default());
        let mut harness = Harness::new(Gui::new(client.clone()));
        harness.resize(1200, 760);
        wait(&mut harness, |gui| !gui.loading && !gui.playlists.is_empty());
        (client, harness)
    }

    #[test]
    fn removing_asks_first() {
        let (client, mut harness) = start();
        assert!(harness.find(Role::Button, "Remove…").is_none(), "nothing to remove from in the library");
        harness.app.source = Source::Playlist("Mix".into());
        harness.app.selection = BTreeSet::from([1]);
        harness.frame();

        harness.click(Role::Button, "Remove…");
        harness.click(Role::Button, "Cancel");
        harness.settle();
        assert!(!harness.app.editing);

        harness.click(Role::Button, "Remove…");
        assert!(client.calls.lock().unwrap().is_empty());
        harness.click(Role::Button, "Remove");
        wait(&mut harness, |gui| !gui.editing && !gui.loading);
        assert_eq!(*client.calls.lock().unwrap(), ["Mix: Two.mp3"]);
        assert!(harness.app.error.is_none());
    }

    #[test]
    fn late_answers_are_dropped_and_errors_shown() {
        let (_, mut harness) = start();
        let late = Message::Tracks(harness.app.request - 1, Ok(Vec::new()));
        harness.app.sender.send(late).unwrap();
        harness.frame();
        assert_eq!(harness.app.tracks.len(), 2);

        harness.click(Role::TextInput, "Filter");
        harness.type_text("bad");
        harness.key(cpui::Key::Enter);
        wait(&mut harness, |gui| !gui.loading);
        assert_eq!(harness.app.error.as_deref(), Some("Bad filter"));
        assert!(harness.app.tracks.is_empty());
    }

    #[test]
    fn the_selection_follows_its_tracks() {
        let (_, mut harness) = start();
        harness.app.selection = BTreeSet::from([1]);
        let moved = Message::Tracks(harness.app.request, Ok(vec![track("Two"), track("New")]));
        harness.app.sender.send(moved).unwrap();
        harness.frame();
        assert_eq!(harness.app.selection, BTreeSet::from([0]));
    }
}
