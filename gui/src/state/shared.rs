//! What all screens use: calls to Tarab off the window's thread, and the playlists.

use std::sync::Arc;
use std::sync::mpsc::{Receiver, Sender, channel};

use cpui::Ui;
use serde::de::DeserializeOwned;

use super::activity::Activity;
use super::changing::Changing;
use super::client::Client;
use super::controls::Controls;
use super::covers::{Art, Covers};
use super::downloads::Lists;
use super::dragging::Dragged;
use super::jobs::Jobs;
use super::library::{Playlist, Source};
use super::likes::Likes;
use super::loaded::{Loaded, answer};
use super::lyrics::SongLyrics;
use super::model::Model;
use super::notice::Notice;
use super::options::Options;
use super::patience::Patience;
use super::preview::Preview;
use super::problem::Problem;
use super::push::Push;
use super::questions::Questions;
use super::reading::Reading;
use super::refused::Refusals;
use super::smart::Unsaved;
use super::trail::Here;
use super::waiting::Waiting;
use crate::fonts::Worn;
use crate::look::Look;
use crate::theme::size;

/// Runs on the UI thread in a later frame.
pub type Task = Box<dyn FnOnce(&mut Model, &mut Ui<'_>) + Send>;

/// What was changed last.
#[derive(Clone, Debug, PartialEq)]
pub enum Undo {
    Playlist(String),
    /// Those of this file.
    Tags(String),
    /// What plays next.
    Queue,
    /// The suggestion with this address was dismissed.
    Dismissed(String),
    Rule(Box<Unsaved>),
    /// The themes, and which one is on.
    Themes,
}

pub struct Shared {
    pub(super) client: Arc<dyn Client>,
    pub(super) sender: Sender<Task>,
    pub controls: Controls,
    pub playlists: Loaded<Vec<Playlist>>,
    pub jobs: Jobs,
    /// The log of what ran, from every place. Newest first.
    pub activity: Activity,
    /// Why the last action failed.
    pub error: Option<Problem>,
    /// Why the last job failed.
    pub problem: Notice,
    /// Why Tarab does not answer now.
    pub offline: Option<String>,
    /// Nothing here can run Tarab by itself: what it does, it does while something of it is open.
    pub without_timers: bool,
    /// Something is being changed: from `hold` to `release`, which count.
    pub editing: bool,
    pub changing: Changing,
    pub patience: Patience,
    /// The music that was asked for and does not play yet.
    pub starting: Option<Vec<String>>,
    /// What Undo restores.
    pub undo: Option<Undo>,
    /// The playlist that the last message offers to open.
    pub offered: Option<String>,
    /// Playlists that have another name now, or got another one than was asked for: what was, and what is.
    pub renamed: Vec<(String, String)>,
    /// Playlists or tracks may have changed since they were read.
    pub stale: bool,
    pub questions: Questions,
    /// What waits until a program is installed.
    pub waiting: Waiting,
    /// What a button would do, before it is pressed.
    pub preview: Preview,
    pub push: Push,
    /// The settings, and choices that Tarab knows.
    pub options: Loaded<Options>,
    /// What Tarab is given to read.
    pub lists_of_songs: Lists,
    /// Songs that were not downloaded.
    pub refusals: Refusals,
    pub covers: Covers,
    pub likes: Likes,
    pub lyrics: SongLyrics,
    /// How often Tarab told by itself what plays.
    pub heard: u64,
    /// How far Tarab is with the files of the library.
    pub reading: Reading,
    /// Songs that the pointer carries.
    pub dragged: Option<Dragged>,
    /// What the GUI wears now, also while a theme is made.
    pub look: Look,
    pub here: Here,
    pub opened: Opened,
}

/// What holds from the start of the GUI to its end.
#[derive(Default)]
pub struct Opened {
    /// The fonts that it started with.
    pub fonts: Worn,
    /// The system draws no bar above the GUI: its buttons are at the top right of the page.
    pub own_bar: bool,
}

impl Shared {
    pub fn new(client: Arc<dyn Client>, lists_of_songs: Lists) -> (Shared, Receiver<Task>) {
        let (sender, inbox) = channel();
        let shared = Shared {
            client,
            sender,
            controls: Controls::default(),
            playlists: Loaded::default(),
            jobs: Jobs::default(),
            activity: Activity::default(),
            error: None,
            problem: Notice::new("problem"),
            offline: None,
            without_timers: false,
            editing: false,
            changing: Changing::default(),
            patience: Patience::default(),
            starting: None,
            undo: None,
            offered: None,
            renamed: Vec::new(),
            stale: false,
            questions: Questions::default(),
            waiting: Waiting::default(),
            preview: Preview::default(),
            push: Push::default(),
            options: Loaded::default(),
            lists_of_songs,
            refusals: Refusals::default(),
            covers: Covers::default(),
            likes: Likes::default(),
            lyrics: SongLyrics::default(),
            heard: 0,
            reading: Reading::default(),
            dragged: None,
            look: Look::default(),
            here: Here::default(),
            opened: Opened::default(),
        };
        (shared, inbox)
    }

    /// How much lower the sidebar and the pages begin, to be clear of the buttons of a bar of our own.
    pub fn top(&self) -> f32 {
        if self.opened.own_bar { size::BELOW_BUTTONS } else { 0.0 }
    }

    /// Forwards what Tarab reports to [`Model::event`]. Sending fails only when the window is gone.
    pub fn listen(&self, ui: &Ui<'_>) {
        let (client, sender, waker) = (self.client.clone(), self.sender.clone(), ui.waker());
        std::thread::spawn(move || {
            client.listen(&|event| {
                let _ = sender.send(Box::new(|model, ui| model.event(ui, event)));
                waker.wake();
            });
        });
    }

    /// Runs `work` on another thread, then `then` with its result in a later frame.
    pub fn call<T: Send + 'static>(
        &self,
        ui: &Ui<'_>,
        work: impl FnOnce(&dyn Client) -> T + Send + 'static,
        then: impl FnOnce(&mut Model, &mut Ui<'_>, T) + Send + 'static,
    ) {
        let (client, sender, waker) = (self.client.clone(), self.sender.clone(), ui.waker());
        std::thread::spawn(move || {
            let result = work(&*client);
            let _ = sender.send(Box::new(|model, ui| then(model, ui, result)));
            waker.wake();
        });
    }

    #[cfg(test)]
    pub fn send(&self, task: Task) {
        self.sender.send(task).unwrap();
    }

    /// Runs `task` when the screen that asks for it is drawn, with access to all others.
    pub fn later(&self, ui: &mut Ui<'_>, task: impl FnOnce(&mut Model, &mut Ui<'_>) + Send + 'static) {
        let _ = self.sender.send(Box::new(task));
        ui.request_repaint();
    }

    /// Fills `slot`, which `find` finds again when the answer arrives.
    pub fn load<T: Send + 'static, E: Into<Problem> + Send + 'static>(
        &self,
        ui: &Ui<'_>,
        slot: &mut Loaded<T>,
        find: fn(&mut Model) -> &mut Loaded<T>,
        work: impl FnOnce(&dyn Client) -> Result<T, E> + Send + 'static,
    ) {
        let request = slot.begin();
        self.call(ui, work, move |model, _, result| find(model).finish(request, result.into()));
    }

    /// Fills `slot` with the data of a command line.
    pub fn read<T: DeserializeOwned + Send + 'static>(
        &self,
        ui: &Ui<'_>,
        slot: &mut Loaded<T>,
        find: fn(&mut Model) -> &mut Loaded<T>,
        args: Vec<String>,
    ) {
        let request = slot.begin();
        let work = move |client: &dyn Client| answer(client.command(&args));
        self.call(ui, work, move |model, _, answer| find(model).finish(request, answer));
    }

    /// Like [`read`](Self::read), for a command that takes long.
    pub fn read_job<T: DeserializeOwned + Send + 'static>(
        &mut self,
        ui: &Ui<'_>,
        title: impl Into<String>,
        slot: &mut Loaded<T>,
        find: fn(&mut Model) -> &mut Loaded<T>,
        args: Vec<String>,
    ) {
        let request = slot.begin();
        self.start(ui, title, args, move |model, _, result| find(model).finish(request, answer(result)));
    }

    /// The playlists, as far as they were read.
    pub fn known_playlists(&self) -> &[Playlist] {
        self.playlists.value.as_deref().unwrap_or_default()
    }

    /// Whether `source` can be shown: only a playlist may be gone.
    pub fn has(&self, source: &Source) -> bool {
        source.playlist().is_none_or(|name| self.known_playlists().iter().any(|p| p.name == *name))
    }

    /// The cover of the playlist `name`, `side` wide.
    pub fn playlist_cover(&mut self, ui: &Ui<'_>, name: &str, side: f32) -> Art {
        let known = self.playlists.value.iter().flatten().find(|playlist| playlist.name == name);
        known.map_or(Art::None, |playlist| self.covers.of_playlist(ui, playlist, side))
    }

    /// The covers of the playlist `name` for a large picture; `None` while they are not known.
    pub fn playlist_mosaic(&mut self, ui: &Ui<'_>, name: &str, side: f32) -> Option<Vec<Art>> {
        let known = self.playlists.value.iter().flatten().find(|playlist| playlist.name == name);
        self.covers.mosaic_of(ui, known?, side)
    }

    pub fn playlist_names(&self) -> Vec<String> {
        self.known_playlists().iter().map(|p| p.name.clone()).collect()
    }
}
