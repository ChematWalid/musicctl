//! The window: what is in it, and where events of musicctl and commands of the user go.

use std::sync::Arc;
use std::sync::mpsc::Receiver;

use cpui::{App, Bitmap, Edges, IconName, Keymap, Options, Ui};

use crate::args;
use crate::components::activity::{StripEvent, activity_strip};
use crate::components::dialogs::{confirm, prompt};
use crate::components::player_bar::{PlayerEvent, player_bar};
use crate::components::problem::problem;
use crate::screens::activity;
use crate::screens::browse::Browse;
use crate::screens::discover::Discover;
use crate::screens::playing::Playing;
use crate::screens::query::Query;
use crate::screens::services::Services;
use crate::screens::settings::Settings;
use crate::screens::smart::Smart;
use crate::screens::stats::Stats;
use crate::screens::upkeep::Upkeep;
use crate::state::client::{Client, Event};
use crate::state::library::{self, Source};
use crate::state::player::Player;
use crate::state::questions::{PROMPT, QUESTION};
use crate::state::shared::{Shared, Task};

cpui::actions! {
    pub enum Command {
        /// Undoes the last change to a playlist, or the undo.
        Undo = "undo",
        PlayPause = "play-pause",
        Search = "search",
        MoveUp = "move-up",
        MoveDown = "move-down",
        Activity = "activity",
    }
}

pub fn options() -> Options {
    // `assets/musicctl-gui.svg` at 128 px. On Wayland the icon comes from the menu entry instead.
    let icon = Bitmap::from_png(include_bytes!("../assets/icon.png")).expect("icon.png is a valid PNG");
    Options::new("musicctl")
        .app_id("musicctl-gui")
        .icon(icon)
        .size(1200, 760)
        .min_size(900, 480)
        .keymap(keymap())
}

pub fn keymap() -> Keymap {
    // No arrow keys or Space: lists and buttons take those, whatever is held with them.
    Keymap::new()
        .bind("mod-z", Command::Undo)
        .bind("mod-p", Command::PlayPause)
        .bind("mod-f", Command::Search)
        .bind("alt-u", Command::MoveUp)
        .bind("alt-d", Command::MoveDown)
}

/// What the middle of the window shows.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Page {
    /// The tracks of `Browse::source`.
    Tracks,
    Playing,
    Query,
    Discover,
    Services,
    Smart,
    Stats,
    Upkeep,
    Settings,
    Activity,
}

pub struct Gui {
    pub shared: Shared,
    inbox: Receiver<Task>,
    started: bool,
    pub page: Page,
    pub player: Player,
    pub browse: Browse,
    pub playing: Playing,
    pub query: Query,
    pub discover: Discover,
    pub services: Services,
    pub smart: Smart,
    pub stats: Stats,
    pub upkeep: Upkeep,
    pub settings: Settings,
}

impl Gui {
    pub fn new(client: Arc<dyn Client>) -> Gui {
        let (shared, inbox) = Shared::new(client);
        Gui {
            shared,
            inbox,
            started: false,
            page: Page::Tracks,
            player: Player::default(),
            browse: Browse::default(),
            playing: Playing::default(),
            query: Query::default(),
            discover: Discover::default(),
            services: Services::default(),
            smart: Smart::default(),
            stats: Stats::default(),
            upkeep: Upkeep::default(),
            settings: Settings::default(),
        }
    }

    /// Shows the tracks of `source` that pass the typed filter.
    pub fn open(&mut self, ui: &Ui<'_>, source: Source) {
        self.page = Page::Tracks;
        self.browse.open(ui, &self.shared, source);
    }

    /// Something that musicctl reported.
    pub fn event(&mut self, ui: &mut Ui<'_>, event: Event) {
        match event {
            Event::Connected => {
                self.shared.offline = None;
                self.catch_up(ui);
                self.shared.control(ui, args!["status"]);
            }
            Event::Lost(why) => {
                self.shared.offline = Some(why);
                self.lose_jobs(ui);
            }
            Event::Progress { job, done, total, message } => {
                self.shared.jobs.progress(&job, done, total, message);
            }
            Event::Log { job, level, message } => {
                let text = if level.is_empty() { message } else { format!("{level}: {message}") };
                self.shared.jobs.log(&job, text);
            }
            Event::Finished { job, envelope } => self.finish(ui, &job, Ok(envelope)),
            Event::Library => self.shared.stale = true,
            Event::Missed => self.catch_up(ui),
            Event::Player(now) => self.player.update(ui, now),
            Event::Unknown => {}
        }
    }

    /// Reads playlists and tracks again after a change, one read at a time however many changes come.
    fn refresh(&mut self, ui: &Ui<'_>) {
        if self.shared.stale && !self.shared.playlists.loading && !self.browse.tracks.loading {
            self.shared.stale = false;
            let mut slot = std::mem::take(&mut self.shared.playlists);
            self.shared.load(ui, &mut slot, |gui| &mut gui.shared.playlists, library::playlists);
            self.shared.playlists = slot;
            self.browse.reload(ui, &self.shared);
        }
    }

    fn sidebar(&mut self, ui: &mut Ui<'_>) {
        // The selected entry: a page, or a playlist.
        let on_tracks = self.page == Page::Tracks;
        let mut page = (self.page, on_tracks.then(|| self.browse.source.clone()));
        let before = page.clone();
        ui.scroll().w(220).h_fill().p(12).gap(2).bg_surface().children(|ui| {
            let library = (Page::Tracks, Some(Source::Library));
            ui.sidebar_item(&mut page, library, "Library").icon(IconName::Music);
            for (item, name, icon) in [
                (Page::Playing, "Now playing", IconName::Mic),
                (Page::Discover, "Discover", IconName::Sparkle),
                (Page::Query, "Query", IconName::Terminal),
                (Page::Smart, "Smart playlists", IconName::Star),
                (Page::Stats, "Statistics", IconName::History),
                (Page::Services, "Sync and services", IconName::Sync),
                (Page::Upkeep, "Maintenance", IconName::Wrench),
                (Page::Settings, "Settings", IconName::Settings),
            ] {
                ui.sidebar_item(&mut page, (item, None), name).icon(icon);
            }
            let running = self.shared.jobs.running();
            let item = ui.sidebar_item(&mut page, (Page::Activity, None), "Activity").icon(IconName::Clock);
            drop(if running > 0 { item.badge(running) } else { item });
            ui.row().w_fill().items_center().justify_between().children(|ui| {
                ui.sidebar_label("Playlists");
                self.browse.playlists_menu(ui, &mut self.shared);
            });
            for playlist in self.shared.playlists.value.iter().flatten() {
                ui.key(&playlist.name, |ui| {
                    let source = Source::Playlist(playlist.name.clone());
                    ui.sidebar_item(&mut page, (Page::Tracks, Some(source)), &playlist.name)
                        .badge(playlist.tracks);
                });
            }
            if let Some(error) = &self.shared.playlists.error {
                ui.text(error).muted().text_sm().w_fill();
            }
        });
        if page != before {
            match page.1 {
                Some(source) => self.open(ui, source),
                None => self.page = page.0,
            }
        }
    }

    fn content(&mut self, ui: &mut Ui<'_>) {
        if let Some(why) = &self.shared.offline {
            ui.alert(format_args!("{why}. Trying again…")).warning().title("No connection to musicctl");
        }
        if let Some(error) = &self.shared.error {
            let closed = ui.row().w_fill().gap(8).items_center().children(|ui| {
                ui.column().w_fill().children(|ui| problem(ui, error));
                ui.button("Dismiss").icon(IconName::Close).icon_only().ghost().tooltip("Dismiss").clicked()
            });
            if closed {
                self.shared.error = None;
            }
        }
        let shared = &mut self.shared;
        ui.key(self.page as u8, |ui| match self.page {
            Page::Tracks => self.browse.show(ui, shared),
            Page::Playing => self.playing.show(ui, shared, &self.player),
            Page::Query => self.query.show(ui, shared),
            Page::Discover => self.discover.show(ui, shared),
            Page::Services => self.services.show(ui, shared),
            Page::Smart => self.smart.show(ui, shared),
            Page::Stats => self.stats.show(ui, shared),
            Page::Upkeep => self.upkeep.show(ui, shared),
            Page::Settings => self.settings.show(ui, shared),
            Page::Activity => activity::show(ui, shared),
        });
    }

    fn activity_strip(&mut self, ui: &mut Ui<'_>) {
        // The one that started first.
        let Some(job) = self.shared.jobs.all().iter().rev().find(|job| job.result.is_none()) else { return };
        let number = job.number;
        match activity_strip(ui, job, self.shared.jobs.running() - 1) {
            Some(StripEvent::Show) => ui.trigger(Command::Activity),
            Some(StripEvent::Cancel) => self.shared.cancel(ui, number),
            None => {}
        }
    }

    fn player_bar(&mut self, ui: &mut Ui<'_>) {
        let position = self.player.position(ui);
        let shared = &mut self.shared;
        match player_bar(ui, &self.player.now, position) {
            Some(PlayerEvent::Previous) => shared.control(ui, args!["previous"]),
            Some(PlayerEvent::Toggle) => self.player.toggle(ui, shared),
            Some(PlayerEvent::Next) => shared.control(ui, args!["next"]),
            Some(PlayerEvent::Stop) => shared.control(ui, args!["stop"]),
            Some(PlayerEvent::Seek(seconds)) => self.player.seek(ui, shared, seconds),
            Some(PlayerEvent::Volume(volume)) => self.player.set_volume(ui, shared, volume),
            Some(PlayerEvent::Lyrics) => self.page = Page::Playing,
            None => {}
        }
        if ui.action(Command::PlayPause) {
            self.player.toggle(ui, &mut self.shared);
        }
    }

    /// The open dialog of [`Shared::ask`](crate::state::shared::Shared::ask) or
    /// [`Shared::prompt`](crate::state::shared::Shared::prompt).
    fn questions(&mut self, ui: &mut Ui<'_>) {
        let shared = &mut self.shared;
        shared.chosen(ui);
        let questions = &mut shared.questions;
        if let Some(question) = &questions.question
            && confirm(ui, QUESTION, &question.title, &question.text, &question.confirm)
            && let Some(question) = questions.question.take()
        {
            shared.later(ui, question.run);
        }
        let questions = &mut shared.questions;
        if let Some(asked) = &mut questions.prompt
            && prompt(ui, PROMPT, &asked.title, &asked.label, &mut asked.value, &asked.confirm)
            && let Some(asked) = questions.prompt.take()
        {
            let value = asked.value.trim().to_owned();
            shared.later(ui, move |gui, ui| (asked.run)(gui, ui, value));
        }
    }
}

impl App for Gui {
    fn ui(&mut self, ui: &mut Ui<'_>) {
        if !self.started {
            self.started = true;
            self.shared.listen(ui);
            ui.set_toast_insets(Edges { bottom: crate::theme::size::PLAYER_BAR, ..Edges::default() });
        }
        while let Ok(task) = self.inbox.try_recv() {
            task(self, ui);
        }
        self.refresh(ui);
        if ui.action(Command::Undo) {
            self.shared.undo(ui);
        }
        if ui.action(Command::Activity) {
            self.page = Page::Activity;
        }
        if ui.action(Command::Search) {
            self.page = Page::Tracks;
            self.browse.focus_search = true;
        }
        ui.column().fill().children(|ui| {
            ui.row().fill().children(|ui| {
                self.sidebar(ui);
                ui.vertical_separator();
                ui.column().fill().p(16).gap(12).children(|ui| self.content(ui));
                if self.page == Page::Tracks {
                    self.browse.details_pane(ui);
                }
            });
            ui.separator();
            self.activity_strip(ui);
            self.player_bar(ui);
        });
        self.questions(ui);
        self.browse.dialogs(ui, &mut self.shared);
    }
}

#[cfg(test)]
pub mod tests {
    use std::sync::Mutex;
    use std::time::Duration;

    use cpui_test::{Harness, Role};
    use serde_json::{Value, json};

    use super::*;
    use crate::state::client::JobId;
    use crate::state::envelope::Envelope;

    /// Playlist "Mix" with three entries, two of them the same file. Records what it is asked to do.
    #[derive(Default)]
    pub struct Fake {
        pub calls: Mutex<Vec<String>>,
        /// Answers to commands that start with this text, instead of success.
        pub answers: Mutex<Vec<(String, Value)>>,
        events: Mutex<Vec<Value>>,
        pub ended: Mutex<Vec<(JobId, Value)>>,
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
                "player status" => json!({"player": null, "state": "stopped"}),
                _ if line.starts_with("list") => json!([row(1, "One"), row(2, "Two"), row(3, "One")]),
                _ => json!({}),
            };
            json!({"ok": true, "data": data, "error": null, "meta": {"warnings": []}})
        }
    }

    impl Client for Fake {
        fn command(&self, args: &[String]) -> Result<Envelope, String> {
            let line = args.join(" ");
            let reads = ["list", "show", "player status"].iter().any(|read| line.starts_with(read));
            if !reads {
                self.calls.lock().unwrap().push(line.clone());
            }
            Ok(serde_json::from_value(self.result(&line)).unwrap())
        }
        fn start(&self, args: &[String]) -> Result<JobId, String> {
            let line = args.join(" ");
            self.calls.lock().unwrap().push(line.clone());
            if self.ended.lock().unwrap().is_empty() {
                self.say(json!({"type": "finished", "job": 1, "envelope": self.result(&line)}));
            }
            std::thread::sleep(Duration::from_millis(30)); // the event overtakes the answer
            Ok(json!(1))
        }
        fn cancel(&self, _: &JobId) -> Result<(), String> {
            Ok(())
        }
        fn ended(&self) -> Result<Vec<(JobId, Envelope)>, String> {
            let ended = self.ended.lock().unwrap().drain(..).collect::<Vec<_>>();
            Ok(ended.into_iter().map(|(job, e)| (job, serde_json::from_value(e).unwrap())).collect())
        }
        fn own_player(&self, player: &str) {
            self.calls.lock().unwrap().push(format!("own {player}"));
        }
        fn listen(&self, report: &dyn Fn(Event)) {
            report(Event::Connected);
            for _ in 0..1000 {
                for event in self.events.lock().unwrap().drain(..) {
                    report(serde_json::from_value(event).unwrap());
                }
                std::thread::sleep(Duration::from_millis(5));
            }
        }
    }

    pub fn wait(harness: &mut Harness<Gui>, done: impl Fn(&Gui) -> bool) {
        for _ in 0..500 {
            harness.frame();
            if done(&harness.app) {
                harness.settle();
                return;
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        panic!("timed out");
    }

    fn idle(gui: &Gui) -> bool {
        let shared = &gui.shared;
        !shared.editing && !shared.stale && !gui.browse.tracks.loading && !gui.browse.tracks.is_new()
    }

    /// A window that shows "Mix".
    pub fn start() -> (Arc<Fake>, Harness<Gui>) {
        let client = Arc::new(Fake::default());
        let mut harness = Harness::new(Gui::new(client.clone()));
        harness.resize(1200, 760);
        wait(&mut harness, idle);
        harness.app.browse.source = Source::Playlist("Mix".into());
        harness.app.shared.stale = true;
        wait(&mut harness, idle);
        (client, harness)
    }

    fn calls(client: &Fake) -> Vec<String> {
        std::mem::take(&mut *client.calls.lock().unwrap())
    }

    #[test]
    fn removing_asks_first_and_drops_one_of_two_equal_entries() {
        let (client, mut harness) = start();
        harness.app.browse.select([2]);
        harness.frame();
        harness.click(Role::Button, "Remove…");
        harness.click(Role::Button, "Cancel");
        harness.settle();
        assert!(calls(&client).is_empty());

        harness.click(Role::Button, "Remove…");
        harness.click(Role::Button, "Remove");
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
        harness.click(Role::Button, "Remove");
        harness.frame();
        wait(&mut harness, idle);
        let calls = calls(&client);
        assert_eq!(calls.last().unwrap(), "playlist drop -- Mix 1 2 3", "{calls:?}");
    }

    #[test]
    fn moving_keeps_the_selection_on_the_moved_tracks() {
        let (client, mut harness) = start();
        harness.app.browse.select([0]);
        harness.frame();
        harness.click(Role::Button, "Move down");
        wait(&mut harness, idle);
        assert_eq!(calls(&client), ["playlist move --to=2 -- Mix 1"]);
        harness.click(Role::Button, "Move down");
        wait(&mut harness, idle);
        assert_eq!(calls(&client), ["playlist move --to=3 -- Mix 2"]);
    }

    #[test]
    fn errors_are_shown_and_playlists_read_again() {
        let (client, mut harness) = start();
        let error = json!({"ok": false, "data": null, "meta": {"warnings": []},
            "error": {"type": "LockTimeout", "message": "A sync is running", "exit_code": 4}});
        client.answers.lock().unwrap().push(("playlist drop".into(), error));
        harness.app.browse.select([0]);
        harness.frame();
        harness.click(Role::Button, "Remove…");
        harness.click(Role::Button, "Remove");
        wait(&mut harness, |gui| gui.shared.error.is_some() && idle(gui));
        assert_eq!(harness.app.shared.error.as_deref(), Some("A sync is running"));
        assert!(harness.app.shared.undo.is_none());
        harness.click(Role::Button, "Dismiss");
        assert!(harness.app.shared.error.is_none());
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

    #[test]
    fn a_missed_result_is_asked_for() {
        let (client, mut harness) = start();
        client.ended.lock().unwrap().push((json!(1), json!({"ok": true, "meta": {"warnings": []}})));
        harness.app.page = Page::Services;
        harness.frame();
        harness.click(Role::Button, "Sync everything");
        // Not `wait`: the spinner of a running job never settles.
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
        assert_eq!(calls(&client), ["player toggle"]);

        let gone = json!({"ok": true, "data": [], "meta": {"warnings": []}});
        client.answers.lock().unwrap().push(("list".into(), gone));
        client.say(json!({"type": "library", "playlists": null}));
        wait(&mut harness, |gui| idle(gui) && gui.browse.source == Source::Library);
    }

    /// Every screen can be drawn before anything was read, at the smallest size.
    #[test]
    fn all_screens_are_drawn() {
        let (_, mut harness) = start();
        harness.resize(900, 480);
        for name in [
            "Now playing",
            "Discover",
            "Query",
            "Smart playlists",
            "Statistics",
            "Sync and services",
            "Maintenance",
            "Settings",
            "Activity",
            "Library",
        ] {
            harness.click(Role::Link, name);
            harness.settle();
        }
        assert_eq!(harness.app.page, Page::Tracks);
    }
}
