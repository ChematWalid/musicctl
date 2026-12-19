//! What all screens use: calls to musicctl off the window's thread, and the playlists.

use std::sync::Arc;
use std::sync::mpsc::{Receiver, Sender, channel};

use cpui::Ui;
use serde::de::DeserializeOwned;

use super::activity::Activity;
use super::client::Client;
use super::covers::Covers;
use super::jobs::Jobs;
use super::library::{Playlist, Track};
use super::loaded::{Loaded, answer};
use super::notice::Notice;
use super::questions::Questions;
use crate::app::Gui;

/// Runs on the UI thread in a later frame.
pub type Task = Box<dyn FnOnce(&mut Gui, &mut Ui<'_>) + Send>;

pub struct Shared {
    pub(super) client: Arc<dyn Client>,
    sender: Sender<Task>,
    pub playlists: Loaded<Vec<Playlist>>,
    pub jobs: Jobs,
    /// The log of what ran, from every place. Newest first.
    pub activity: Activity,
    /// Why the last action failed.
    pub error: Option<String>,
    /// Why the last job failed.
    pub problem: Notice,
    /// Why musicctl does not answer now.
    pub offline: Option<String>,
    /// A playlist is being changed.
    pub editing: bool,
    /// The playlist that Undo restores.
    pub undo: Option<String>,
    /// Playlists or tracks may have changed since they were read.
    pub stale: bool,
    pub questions: Questions,
    pub covers: Covers,
    /// What was asked to be played, in its order; empty when that is not known.
    pub queue: Vec<Track>,
}

impl Shared {
    pub fn new(client: Arc<dyn Client>) -> (Shared, Receiver<Task>) {
        let (sender, inbox) = channel();
        let shared = Shared {
            client,
            sender,
            playlists: Loaded::default(),
            jobs: Jobs::default(),
            activity: Activity::default(),
            error: None,
            problem: Notice::new("problem"),
            offline: None,
            editing: false,
            undo: None,
            stale: false,
            questions: Questions::default(),
            covers: Covers::default(),
            queue: Vec::new(),
        };
        (shared, inbox)
    }

    /// Forwards what musicctl reports to [`Gui::event`].
    pub fn listen(&self, ui: &Ui<'_>) {
        let (client, sender, waker) = (self.client.clone(), self.sender.clone(), ui.waker());
        std::thread::spawn(move || {
            client.listen(&|event| {
                // Sending fails only when the window is gone.
                let _ = sender.send(Box::new(|gui, ui| gui.event(ui, event)));
                waker.wake();
            });
        });
    }

    /// Runs `work` on another thread, then `then` with its result in a later frame.
    pub fn call<T: Send + 'static>(
        &self,
        ui: &Ui<'_>,
        work: impl FnOnce(&dyn Client) -> T + Send + 'static,
        then: impl FnOnce(&mut Gui, &mut Ui<'_>, T) + Send + 'static,
    ) {
        let (client, sender, waker) = (self.client.clone(), self.sender.clone(), ui.waker());
        std::thread::spawn(move || {
            let result = work(&*client);
            let _ = sender.send(Box::new(|gui, ui| then(gui, ui, result)));
            waker.wake();
        });
    }

    /// Runs `task` when the screen that asks for it is drawn, with access to all others.
    pub fn later(&self, ui: &mut Ui<'_>, task: impl FnOnce(&mut Gui, &mut Ui<'_>) + Send + 'static) {
        let _ = self.sender.send(Box::new(task));
        ui.request_repaint();
    }

    /// Fills `slot`, which `find` finds again when the answer arrives.
    pub fn load<T: Send + 'static>(
        &self,
        ui: &Ui<'_>,
        slot: &mut Loaded<T>,
        find: fn(&mut Gui) -> &mut Loaded<T>,
        work: impl FnOnce(&dyn Client) -> Result<T, String> + Send + 'static,
    ) {
        let request = slot.begin();
        self.call(ui, work, move |gui, _, result| find(gui).finish(request, result.into()));
    }

    /// Fills `slot` with the data of a command line.
    pub fn read<T: DeserializeOwned + Send + 'static>(
        &self,
        ui: &Ui<'_>,
        slot: &mut Loaded<T>,
        find: fn(&mut Gui) -> &mut Loaded<T>,
        args: Vec<String>,
    ) {
        let request = slot.begin();
        let work = move |client: &dyn Client| answer(client.command(&args));
        self.call(ui, work, move |gui, _, answer| find(gui).finish(request, answer));
    }

    /// Like [`read`](Self::read), for a command that takes long.
    pub fn read_job<T: DeserializeOwned + Send + 'static>(
        &mut self,
        ui: &Ui<'_>,
        title: impl Into<String>,
        slot: &mut Loaded<T>,
        find: fn(&mut Gui) -> &mut Loaded<T>,
        args: Vec<String>,
    ) {
        let request = slot.begin();
        self.start(ui, title, args, move |gui, _, result| find(gui).finish(request, answer(result)));
    }

    /// The playlists, as far as they were read.
    pub fn known_playlists(&self) -> &[Playlist] {
        self.playlists.value.as_deref().unwrap_or_default()
    }

    pub fn playlist_names(&self) -> Vec<String> {
        self.known_playlists().iter().map(|p| p.name.clone()).collect()
    }

    /// Choices for a combobox. Its fields do not shorten what they show.
    pub fn playlist_options(&self) -> Vec<(String, String)> {
        let short = |name: &str| match name.char_indices().nth(30) {
            Some((end, _)) => format!("{}…", &name[..end]),
            None => name.to_owned(),
        };
        self.playlist_names().into_iter().map(|name| (name.clone(), short(&name))).collect()
    }
}
