//! The whole window against a Tarab that only says what it is told to.

use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use cpui_test::{Harness, Role, Setup};
use serde_json::{Value, json};

mod all_playlists;
mod any_font;
mod basics;
mod clickable;
mod clickable_pages;
mod closing;
mod collections;
mod daily;
mod days_that_go;
mod dismiss;
mod dragging;
mod edit_lyrics;
mod features;
mod fetch_lyrics;
mod findings;
mod fonts;
mod gallery;
mod gaps;
mod home;
mod keys;
mod large_text;
mod likes;
mod lyric_words;
mod many_songs;
mod missing_songs;
mod new_playlist;
mod no_timers;
mod nothing_lost;
mod odd_names;
mod one_message;
mod one_run;
mod own_bar;
mod page_stays;
mod phone;
mod pick;
mod placing;
mod plain_ways;
mod plain_words;
mod player;
mod playing_now;
mod playlist_cover;
mod playlist_selection;
mod push;
mod queue_selection;
mod reach;
mod reading;
mod refused;
mod remedies;
mod reordering;
mod same_menus;
mod search;
mod secrets;
mod seen_at_once;
mod setting_groups;
mod settings;
mod setup;
mod sidebar;
mod sorting;

mod broken_settings;
mod changed_meanwhile;
mod kept_keys;
mod kept_typing;
mod leads_to;
mod menus;
mod messages;
mod missing_disk;
mod set_aside;
mod suggestions;
mod tag_dialog;
mod taste;
mod themes;
mod tools;
mod tours;
mod updated;
mod updates;
mod waiting;
mod way_back;
mod ways;
mod year;

use super::*;
use crate::nav::Page;
use crate::state::client::{Client, Event, JobId, Started, State};
use crate::state::envelope::Envelope;
use crate::state::library::Source;

/// The answer of `tarab theme list` when nobody has a theme of their own; a test in `tests/test_themes.py` keeps it
/// as it is.
pub const THEMES: &str = include_str!("tests/themes.json");

/// Playlist "Mix" with three entries, two of them the same file. Records what it is asked to do.
#[derive(Default)]
pub struct Fake {
    pub calls: Mutex<Vec<String>>,
    /// How often it was asked for the themes.
    pub themes_read: Mutex<usize>,
    /// How often it was asked whether it is time to look for a newer version.
    pub looks: Mutex<usize>,
    /// What the jobs among them are called.
    pub titles: Mutex<Vec<String>>,
    /// The searches among what it is asked.
    pub searches: Mutex<Vec<String>>,
    /// The command line that is answered only when this is another one.
    pub held: Mutex<Option<String>>,
    /// The change that is held was called off.
    cancelled: Mutex<bool>,
    /// It has begun already, so that does nothing.
    pub too_late: Mutex<bool>,
    /// Its answer to that takes long.
    pub slow_to_cancel: Mutex<bool>,
    /// How often it was asked for that.
    pub waits: Mutex<u32>,
    /// The files whose covers it was asked for, by command.
    covers: Mutex<Vec<Vec<String>>>,
    /// Answers to commands that start with this text, instead of success.
    pub answers: Mutex<Vec<(String, Value)>>,
    events: Mutex<Vec<Value>>,
    pub ended: Mutex<Vec<(JobId, Value)>>,
    started: Mutex<u64>,
    pub owned: Mutex<Option<String>>,
    /// The keys and passwords that it was given.
    pub secrets: Mutex<Vec<(String, Option<String>)>>,
    /// What it answers to one.
    pub kept: Mutex<Value>,
    pub refuses: Mutex<Option<String>>,
    /// How many jobs were to be cancelled.
    pub cancels: Mutex<u32>,
    /// It was started by the window, and ends with it.
    pub is_own: Mutex<bool>,
    /// The player of the preview.
    pub previews: Mutex<Option<String>>,
}

impl Fake {
    pub fn say(&self, event: Value) {
        self.events.lock().unwrap().push(event);
    }

    fn result(&self, line: &str) -> Value {
        let answers = self.answers.lock().unwrap();
        if let Some((_, answer)) = answers.iter().find(|(start, _)| line.starts_with(start)) {
            return answer.clone();
        }
        let row = |index, title| {
            json!({"index": index, "label": format!("A - {title}"), "artist": "A", "title": title,
                   "file": format!("{title}.mp3"), "duration": 60})
        };
        let data = match line {
            "list" => json!([{"name": "Mix", "tracks": 3}, {"name": "Other", "tracks": 0}]),
            "activity --limit=200" => json!([]),
            "player status" => json!({"player": null, "state": "stopped"}),
            "player last" => Value::Null,
            "home" => json!({"greeting": "Good evening", "songs": 3, "plays": 3, "sections": []}),
            "recommend last" => json!({"recommendations": []}),
            "config options" => settings::options(&[]),
            "theme list" => serde_json::from_str(THEMES).unwrap(),
            _ if line.starts_with("query -- list") => json!({"tracks": [row(1, "One")]}),
            _ if line.starts_with("list") => json!([row(1, "One"), row(2, "Two"), row(3, "One")]),
            _ => json!({}),
        };
        json!({"ok": true, "data": data, "error": null, "meta": {"warnings": []}})
    }
}

impl Client for Fake {
    /// All have the same cover, except these. An answer that is held tells what was true when it was asked for.
    fn command(&self, args: &[String]) -> Result<Envelope, String> {
        let line = args.join(" ");
        if args[0] == "cover" {
            let icon = concat!(env!("CARGO_MANIFEST_DIR"), "/assets/icons/128.png");
            let files = &args[2..];
            let has = |file: &str| !["Two.mp3", "Song.mp3"].contains(&file);
            let rows = files.iter().map(|f| json!({"file": f, "cover": has(f).then_some(icon)}));
            let envelope = json!({"ok": true, "data": rows.collect::<Vec<_>>(), "error": null, "meta": {}});
            self.covers.lock().unwrap().push(files.to_vec());
            return Ok(serde_json::from_value(envelope).unwrap());
        }
        if args[0] == "search" {
            self.searches.lock().unwrap().push(line.clone());
        }
        let reads = [
            "config options",
            "config show",
            "home",
            "library show",
            "liked",
            "list",
            "search",
            "setup",
            "show",
            "player status",
            "player last",
            "query -- list",
            "activity",
            "recommend last",
            "recommend days",
            "timer status",
            "phone status",
            "theme list",
            "theme check",
            "update check",
        ];
        if line.contains("| play")
            || line.contains("| add ")
            || line.starts_with("setup -")
            || !reads.iter().any(|read| line.starts_with(read))
        {
            self.calls.lock().unwrap().push(line.clone());
        }
        *self.looks.lock().unwrap() += usize::from(line == "update check --if-due");
        *self.themes_read.lock().unwrap() += usize::from(line == "theme list");
        let result = self.result(&line);
        if self.held.lock().unwrap().as_ref() == Some(&line) {
            *self.waits.lock().unwrap() += 1;
        }
        while self.held.lock().unwrap().as_ref() == Some(&line) {
            std::thread::sleep(Duration::from_millis(1));
        }
        Ok(serde_json::from_value(result).unwrap())
    }
    fn change(&self, args: &[String], _: &str) -> Result<Envelope, String> {
        let done = self.command(args);
        if !std::mem::take(&mut *self.cancelled.lock().unwrap()) {
            return done;
        }
        let error = json!({"type": "JobCancelled", "message": "Cancelled.", "exit_code": 130});
        Ok(serde_json::from_value(json!({"ok": false, "error": error, "meta": {}})).unwrap())
    }
    fn cancel_change(&self, _: &str) -> Result<(), String> {
        while *self.slow_to_cancel.lock().unwrap() {
            std::thread::sleep(Duration::from_millis(1));
        }
        *self.cancelled.lock().unwrap() = !*self.too_late.lock().unwrap();
        *self.held.lock().unwrap() = None;
        Ok(())
    }
    /// The event overtakes the answer.
    fn start(&self, args: &[String], title: &str) -> Result<Started, String> {
        let line = args.join(" ");
        self.calls.lock().unwrap().push(line.clone());
        self.titles.lock().unwrap().push(title.to_owned());
        let job = {
            let mut started = self.started.lock().unwrap();
            *started += 1;
            *started
        };
        if self.ended.lock().unwrap().is_empty() {
            self.say(json!({"type": "finished", "job": job, "envelope": self.result(&line)}));
        }
        std::thread::sleep(Duration::from_millis(30));
        Ok(Started { job: json!(job), entry: job.to_string() })
    }
    fn secret(&self, key: &str, value: Option<&str>) -> Result<Value, String> {
        self.secrets.lock().unwrap().push((key.to_owned(), value.map(str::to_owned)));
        let refused = self.refuses.lock().unwrap().clone();
        refused.map_or_else(|| Ok(self.kept.lock().unwrap().clone()), Err)
    }
    fn phone_password(&self) -> Result<Value, String> {
        self.calls.lock().unwrap().push("a new password for the phone".into());
        Ok(json!({"user": "tarab", "password": phone::MADE}))
    }
    fn start_apart(&self, args: &[String]) -> Result<(), String> {
        self.calls.lock().unwrap().push(format!("apart: {}", args.join(" ")));
        self.refuses.lock().unwrap().clone().map_or(Ok(()), Err)
    }
    fn cancel(&self, _: &JobId) -> Result<(), String> {
        *self.cancels.lock().unwrap() += 1;
        self.refuses.lock().unwrap().clone().map_or(Ok(()), Err)
    }
    fn capabilities(&self) -> Result<Value, String> {
        Ok(
            json!({"stages": {"library": {"kind": "source", "help": "Every song in the library", "usage": "library"},
            "browse": {"kind": "either", "help": "Pick", "usage": "browse", "refused": true}},
            "fields": {"genre": {"kind": "text", "help": "genre"}}}),
        )
    }
    fn ended(&self) -> Result<Vec<(JobId, Envelope)>, String> {
        let ended = self.ended.lock().unwrap().drain(..).collect::<Vec<_>>();
        Ok(ended.into_iter().map(|(job, e)| (job, serde_json::from_value(e).unwrap())).collect())
    }
    fn ends_with_window(&self) -> bool {
        *self.is_own.lock().unwrap()
    }
    fn own_player(&self, player: Option<&str>) {
        self.calls.lock().unwrap().push(format!("own {}", player.unwrap_or("nothing")));
        *self.owned.lock().unwrap() = player.map(str::to_owned);
    }
    fn owned_player(&self) -> Option<String> {
        self.owned.lock().unwrap().clone()
    }
    fn own_preview(&self, player: Option<&str>) {
        *self.previews.lock().unwrap() = player.map(str::to_owned);
    }
    /// It waits longer than any test takes, also on a busy machine.
    fn listen(&self, report: &dyn Fn(Event)) {
        report(Event::Connected);
        for _ in 0..20_000 {
            for event in self.events.lock().unwrap().drain(..) {
                report(serde_json::from_value(event).unwrap());
            }
            std::thread::sleep(Duration::from_millis(5));
        }
    }
}

/// Only reached when something is wrong, also on a slow machine that draws a large picture.
const DEADLINE: Duration = Duration::from_secs(30);

/// Draws until `done`. What moves all the time, such as a spinner, does not have to settle.
pub fn draw_until(harness: &mut Harness<Gui>, wanted: &str, mut done: impl FnMut(&Harness<Gui>) -> bool) {
    let started = Instant::now();
    loop {
        harness.frame();
        if done(harness) {
            return;
        }
        assert!(started.elapsed() < DEADLINE, "never happened: {wanted}");
        std::thread::sleep(Duration::from_millis(10));
    }
}

pub fn wait(harness: &mut Harness<Gui>, done: impl Fn(&Gui) -> bool) {
    draw_until(harness, "what the test waits for", |harness| done(&harness.app));
    harness.settle();
}

fn idle(gui: &Gui) -> bool {
    let shared = &gui.shared;
    let plays = &gui.overview.plays;
    !plays.loading
        && !plays.is_new()
        && !shared.editing
        && !shared.stale
        && !shared.playlists.loading
        && !gui.browse.tracks.loading
        && !gui.browse.tracks.is_new()
}

/// All that is read at the start is there. What came later could move the page away from under a click of a test.
fn is_begun(gui: &Gui) -> bool {
    fn is_there<T>(slot: &crate::state::loaded::Loaded<T>) -> bool {
        !slot.is_new() && !slot.loading
    }
    is_there(&gui.model.themes.list) && is_there(&gui.shared.options) && is_there(&gui.shared.activity)
}

/// A window that shows "Mix".
pub fn start() -> (Arc<Fake>, Harness<Gui>) {
    start_with(usual())
}

/// The colours and the fonts that the GUI has at first.
pub fn usual() -> Setup {
    let fonts = theme::fonts(&crate::fonts::Fonts::default());
    Setup::new().theme(theme::light(Tint::default())).fonts(fonts)
}

/// The day is fixed, as Home is another one around the end of a year.
fn start_with(setup: Setup) -> (Arc<Fake>, Harness<Gui>) {
    let client = Arc::new(Fake::default());
    let mut window = Window::default();
    window.state.page = Page::Tracks;
    let mut gui = Gui::new(client.clone(), window);
    gui.home.today = || cpui::Date::new(2026, 7, 1).unwrap();
    let mut harness = Harness::with(setup, gui);
    harness.resize(1200, 760);
    wait(&mut harness, idle);
    harness.app.browse.source = Source::Playlist("Mix".into());
    harness.app.shared.stale = true;
    wait(&mut harness, |gui| idle(gui) && is_begun(gui));
    (client, harness)
}

/// Chooses `item` in the menu of `row`, from 0.
fn choose(harness: &mut Harness<Gui>, row: usize, item: &str) {
    let rows = harness.all(Role::Row);
    harness.secondary_click_at(rows[row].center());
    harness.click(Role::MenuItem, item);
}

/// The same for an item that is in the menu "Move".
fn choose_move(harness: &mut Harness<Gui>, row: usize, item: &str) {
    choose(harness, row, "Move");
    harness.click(Role::MenuItem, item);
}

/// Opens a page of the group "Tools".
fn open_tool(harness: &mut Harness<Gui>, name: &str) {
    if harness.find(Role::Link, name).is_none() {
        harness.click(Role::Button, "Tools");
        harness.settle();
    }
    harness.click(Role::Link, name);
}

/// Uses `text` as the user's own filter.
fn filter_by(harness: &mut Harness<Gui>, text: &str) {
    if harness.find(Role::TextInput, "Filter").is_none() {
        let button = harness
            .all(Role::Button)
            .into_iter()
            .find(|it| it.name().unwrap_or_default().starts_with("Filter"));
        harness.click_at(button.expect("the button of the filter").center());
        harness.settle();
    }
    harness.click(Role::TextInput, "Filter");
    harness.shortcut(cpui::Shortcut::command('a'));
    harness.type_text(text);
    harness.key(cpui::Key::Enter);
}

/// Whether some widget says `text`. An alert with a title has its text as the value.
fn shows(harness: &Harness<Gui>, text: &str) -> bool {
    [Role::Label, Role::Alert, Role::Status, Role::Button, Role::Heading]
        .into_iter()
        .flat_map(|role| harness.all(role))
        .any(|it| [it.name(), it.node.value()].into_iter().flatten().any(|words| words.contains(text)))
}

/// Keeps what the window shows as `$TARAB_PICTURES/name.ppm`, for somebody to look at.
fn picture(harness: &Harness<Gui>, name: &str) {
    let Some(folder) = std::env::var_os("TARAB_PICTURES") else { return };
    let shot = harness.snapshot();
    let mut ppm = format!("P6 {} {} 255\n", shot.width, shot.height).into_bytes();
    ppm.extend(shot.pixels.iter().flat_map(|pixel| pixel.to_be_bytes().into_iter().skip(1)));
    std::fs::write(std::path::Path::new(&folder).join(format!("{name}.ppm")), ppm).unwrap();
}

fn calls(client: &Fake) -> Vec<String> {
    std::mem::take(&mut *client.calls.lock().unwrap())
}

#[test]
fn removing_drops_one_of_two_equal_entries_and_undo_brings_it_back() {
    let (client, mut harness) = start();
    choose(&mut harness, 2, "Remove");
    harness.frame();
    wait(&mut harness, |gui| idle(gui) && gui.shared.undo.is_some());
    assert_eq!(calls(&client), ["playlist drop -- Mix 3"]);

    harness.click(Role::Button, "Undo");
    harness.frame();
    wait(&mut harness, idle);
    assert_eq!(calls(&client), ["undo -- Mix"]);
}

#[test]
fn keys_in_the_menu_of_tracks_keep_the_selection() {
    let (client, mut harness) = start();
    let rows = harness.all(Role::Row);
    harness.click_at(rows[1].center());
    harness.app.browse.select([0, 1, 2]);
    harness.frame();
    harness.secondary_click_at(rows[1].center());
    harness.key(cpui::Key::Up);
    harness.key(cpui::Key::Enter);
    harness.settle();
    harness.frame();
    wait(&mut harness, idle);
    let calls = calls(&client);
    assert_eq!(calls.last().unwrap(), "playlist drop -- Mix 1 2 3", "{calls:?}");
}

#[test]
fn the_menu_of_a_playlist_changes_it() {
    let (client, mut harness) = start();
    for (item, call) in [("Shuffle the order", "shuffle -- Mix"), ("Remove duplicates", "dedupe -- Mix")] {
        harness.click(Role::Button, "More");
        harness.click(Role::MenuItem, item);
        wait(&mut harness, |gui| idle(gui) && !client.calls.lock().unwrap().is_empty());
        assert_eq!(calls(&client), [call]);
    }
}

#[test]
fn moving_keeps_the_selection_on_the_moved_tracks() {
    let (client, mut harness) = start();
    choose_move(&mut harness, 0, "Move down");
    wait(&mut harness, idle);
    assert_eq!(calls(&client), ["playlist move --to=2 -- Mix 1"]);
    choose_move(&mut harness, 1, "Move down");
    wait(&mut harness, idle);
    assert_eq!(calls(&client), ["playlist move --to=3 -- Mix 2"]);
}

/// The answer belongs to this page.
#[test]
fn errors_are_shown_and_playlists_read_again() {
    let (client, mut harness) = start();
    let error = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "LockTimeout", "message": "A sync is running", "exit_code": 4}});
    client.answers.lock().unwrap().push(("playlist drop".into(), error));
    choose(&mut harness, 0, "Remove");
    let before = harness.get(Role::Button, "More").rect();
    wait(&mut harness, |gui| idle(gui) && gui.error.is_shown());
    assert!(harness.app.shared.undo.is_none());
    assert!(shows(&harness, "A sync is running"));
    assert_eq!(harness.get(Role::Button, "More").rect(), before, "it pushes nothing away");
    open_tool(&mut harness, "Query");
    harness.settle();
    assert!(!shows(&harness, "A sync is running"));
}

#[test]
fn a_job_may_finish_before_it_has_a_number() {
    let (client, mut harness) = start();
    harness.app.page = Page::Services;
    harness.frame();
    harness.click(Role::Button, "Sync everything");
    wait(&mut harness, |gui| gui.shared.jobs.running() == 0);
    assert_eq!(calls(&client), ["sync"]);
    assert!(harness.app.shared.error.is_none());
}

/// Not with `wait`: the spinner of a running job never settles.
#[test]
fn a_missed_result_is_asked_for() {
    let (client, mut harness) = start();
    client.ended.lock().unwrap().push((json!(1), json!({"ok": true, "meta": {"warnings": []}})));
    harness.app.page = Page::Services;
    harness.frame();
    harness.click(Role::Button, "Sync everything");
    for _ in 0..10 {
        harness.frame();
        std::thread::sleep(Duration::from_millis(10));
    }
    assert_eq!(harness.app.shared.jobs.running(), 1);
    client.say(json!({"type": "missed"}));
    wait(&mut harness, |gui| gui.shared.jobs.running() == 0);
}

#[test]
fn events_move_the_player_and_refresh_the_lists() {
    let (client, mut harness) = start();
    client.say(json!({"type": "player", "player": "mpv", "state": "playing", "title": "Song",
        "position": 10.0, "duration": 60.0, "volume": 50, "can_seek": true}));
    wait(&mut harness, |gui| gui.player.now.player.is_some());
    harness.click(Role::Button, "Pause");
    wait(&mut harness, |_| !client.calls.lock().unwrap().is_empty());
    assert_eq!(calls(&client), ["player pause"]);

    let gone = json!({"ok": true, "data": [], "meta": {"warnings": []}});
    client.answers.lock().unwrap().push(("list".into(), gone));
    client.say(json!({"type": "library", "playlists": null}));
    wait(&mut harness, |gui| idle(gui) && gui.browse.source == Source::Library);
}

#[test]
fn next_is_off_on_the_last_song_and_previous_is_not() {
    let (client, mut harness) = start();
    let says = |next: Value| {
        client.say(json!({"type": "player", "player": "mpv", "state": "playing", "title": "Song",
            "has_next": next, "has_previous": false}));
    };
    let off = |harness: &Harness<Gui>, name| harness.get(Role::Button, name).node.is_disabled();
    says(json!(false));
    wait(&mut harness, |gui| gui.player.now.has_next == Some(false));
    assert!(off(&harness, "Next") && !off(&harness, "Previous"));
    assert_eq!(harness.get(Role::Button, "Next").node.description(), Some("This is the last song"));
    harness.click(Role::Button, "Next");
    harness.settle();
    assert!(calls(&client).is_empty());
    for next in [json!(true), Value::Null] {
        says(next.clone());
        wait(&mut harness, |gui| json!(gui.player.now.has_next) == next);
        assert!(!off(&harness, "Next"));
    }
}

#[test]
fn what_played_last_can_only_be_resumed() {
    let (client, mut harness) = start();
    let last = json!({"ok": true, "meta": {}, "data": {"player": null, "state": "stopped", "title": "Song"}});
    client.answers.lock().unwrap().push(("player last".into(), last));
    client.say(json!({"type": "player", "player": null, "state": "stopped"}));
    wait(&mut harness, |gui| gui.player.now.title.is_some());
    let off = |name| harness.get(Role::Button, name).node.is_disabled();
    assert!(!off("Resume") && off("Previous") && off("Next"));
}

/// Every screen can be drawn before anything was read, at the smallest size.
#[test]
fn all_screens_are_drawn() {
    let (_, mut harness) = start();
    harness.resize(900, 480);
    for page in Page::ALL {
        harness.app.page = page;
        harness.settle();
    }
}

/// A window that shows the lyrics of a song: a line every 2 s, 100 of them.
fn start_lyrics(position: f64) -> (Arc<Fake>, Harness<Gui>) {
    start_lyrics_with(Setup::new(), position)
}

fn start_lyrics_with(setup: Setup, position: f64) -> (Arc<Fake>, Harness<Gui>) {
    let line = |n| json!({"start": n * 2, "end": n * 2 + 2, "text": format!("Line {n}"), "words": []});
    start_song(setup, (0..100).map(line).collect(), position)
}

/// A window that shows these lyrics while their song plays.
fn start_song(setup: Setup, lines: Value, position: f64) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start_with(setup);
    let song = json!({"ok": true, "meta": {"warnings": []},
        "data": {"title": "Song", "file": "Song.mp3", "timed": lines}});
    client.answers.lock().unwrap().push(("show".into(), song));
    play(&client, &mut harness, "Song.mp3", position);
    harness.click(Role::Button, "Now playing");
    wait(&mut harness, |gui| gui.words.value.is_some());
    (client, harness)
}

/// The player says that it plays `file` from `position`, which may be where it was already.
///
/// It says the same to whoever asks: the GUI does so at its start, and that answer may come after the event.
fn play(client: &Fake, harness: &mut Harness<Gui>, file: &str, position: f64) {
    let before = harness.app.shared.heard;
    let mut now = json!({"player": "mpv", "state": "playing", "title": "Song", "file": file, "position": position,
        "duration": 200.0, "can_seek": true});
    features::answer(client, "player status", now.clone());
    now["type"] = "player".into();
    client.say(now);
    let is_heard = |gui: &Gui| {
        let now = &gui.player.now;
        gui.shared.heard > before
            && now.state == State::Playing
            && now.file.as_deref() == Some(file)
            && now.position == Some(position)
    };
    wait(harness, is_heard);
}

/// Asserts that the line is near the middle of the lyrics, which are as high as what is between the choice above them and the player bar.
#[track_caller]
fn assert_in_middle(harness: &Harness<Gui>, line: u32) {
    let y = harness.get(Role::Link, &format!("Line {line}")).center().1;
    let middle = (760.0 - size::PLAYER_BAR + size::STAGE_CHOICE) / 2.0;
    assert!((y - middle).abs() < 20.0, "line {line} is at {y}");
}

#[test]
fn lyrics_follow_the_song() {
    let (client, mut harness) = start_lyrics(101.0);
    assert_in_middle(&harness, 50);
    harness.advance(Duration::from_secs(10));
    assert_in_middle(&harness, 55);

    play(&client, &mut harness, "Song.mp3", 41.0);
    assert_in_middle(&harness, 20);
    play(&client, &mut harness, "Other.mp3", 141.0);
    wait(&mut harness, |gui| gui.words.value.is_some());
    assert_in_middle(&harness, 70);

    harness.click(Role::Link, "Library");
    harness.advance(Duration::from_secs(20));
    harness.click(Role::Button, "Now playing");
    assert_in_middle(&harness, 80);
}

#[test]
fn lyrics_stay_where_the_user_scrolls_them() {
    let (client, mut harness) = start_lyrics(101.0);
    let y = |harness: &Harness<Gui>| harness.get(Role::Link, "Line 60").center().1;
    harness.scroll_at((700.0, 380.0), 0.0, 300.0);
    harness.settle();
    let before = y(&harness);
    harness.advance(Duration::from_secs(4));
    assert!((y(&harness) - before).abs() < 20.0);
    harness.advance(Duration::from_secs(2));
    assert_in_middle(&harness, 53);
    assert!(harness.find(Role::Button, "Follow the song").is_none());

    harness.scroll_at((700.0, 380.0), 0.0, 300.0);
    harness.frame();
    harness.click(Role::Button, "Follow the song");
    harness.settle();
    assert_in_middle(&harness, 53);

    harness.click(Role::Link, "Line 56");
    wait(&mut harness, |_| !client.calls.lock().unwrap().is_empty());
    assert_eq!(calls(&client), ["player seek 112.00"]);
}

/// With motion on, a new line moves there over several frames and never back.
#[test]
fn lyrics_move_smoothly() {
    let (_, mut harness) = start_lyrics_with(Setup::new().motion(true), 101.0);
    let mut at = vec![harness.get(Role::Link, "Line 51").center().1];
    for _ in 0..90 {
        harness.advance(Duration::from_millis(16));
        at.push(harness.get(Role::Link, "Line 51").center().1);
    }
    let steps: Vec<_> = at.windows(2).map(|y| y[0] - y[1]).filter(|step| step.abs() > 0.5).collect();
    assert!(steps.len() > 5 && steps.iter().all(|step| (0.0..12.0).contains(step)), "{steps:?}");
    assert_in_middle(&harness, 51);
}

/// Another library may have other covers.
#[test]
fn covers_are_asked_for_once_and_only_near_the_screen() {
    let (client, mut harness) = start();
    let art = |h: &mut Harness<Gui>, file: &str| {
        let known = h.app.shared.covers.known(file);
        known.map(|path| path.is_some())
    };
    wait(&mut harness, |gui| gui.shared.covers.known("One.mp3").is_some());
    assert_eq!((art(&mut harness, "One.mp3"), art(&mut harness, "Two.mp3")), (Some(true), Some(false)));

    let rows: Vec<_> = (0..400)
        .map(|i| json!({"index": i + 1, "label": format!("A - {i}"), "artist": "A", "title": format!("{i}"), "file": format!("{i}.mp3")}))
        .collect();
    let many = json!({"ok": true, "data": rows, "error": null, "meta": {}});
    client.answers.lock().unwrap().push(("list -- Mix".into(), many));
    client.covers.lock().unwrap().clear();
    client.say(json!({"type": "library"}));
    wait(&mut harness, |gui| idle(gui) && gui.shared.covers.known("5.mp3").is_some());
    wait(&mut harness, |gui| !gui.shared.covers.is_loading());
    let asked = std::mem::take(&mut *client.covers.lock().unwrap());
    assert!(asked.iter().all(|files| files.len() <= 8), "the first ones do not wait for all");
    let mut files = asked.concat();
    let count = files.len();
    assert!((10..150).contains(&count), "{count} of 400 rows are near the screen");
    files.sort_unstable();
    files.dedup();
    assert_eq!(files.len(), count, "each once");
    for _ in 0..5 {
        harness.frame();
    }
    assert!(client.covers.lock().unwrap().is_empty(), "nothing new is on screen");

    client.say(json!({"type": "library"}));
    wait(&mut harness, |_| client.covers.lock().unwrap().concat().contains(&"5.mp3".to_owned()));
}

/// It went away and came back with every frame.
#[test]
fn the_play_button_on_a_cover_stays_under_the_pointer() {
    let (client, mut harness) = start();
    wait(&mut harness, |gui| idle(gui) && gui.shared.covers.known("One.mp3").is_some());
    let rows = harness.all(Role::Row);
    harness.move_to(rows.last().unwrap().center());
    harness.settle();
    let button = harness.get(Role::Button, "Play One").center();
    harness.move_to(button);
    for _ in 0..4 {
        harness.frame();
        assert!(harness.find(Role::Button, "Play One").is_some());
    }
    harness.click_at(button);
    harness.frame();
    features::until_called(&client, &mut harness, "play --background --start 3 --song=One.mp3 -- Mix");
}
