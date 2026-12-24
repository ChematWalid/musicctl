//! The commands to the player: one after the other, in the order in which they were asked for.

use std::sync::mpsc::{Receiver, Sender, channel};

use cpui::Ui;

use super::client::Playback;
use super::message::message;
use super::model::Model;
use super::problem::Problem;
use super::shared::Shared;
use crate::args;

/// The key of its messages, of which one shows at a time.
pub const PLAYER: &str = "player";

type Done = Box<dyn FnOnce(Option<Result<Playback, Problem>>) + Send>;

/// Actions that say where to go. When two of a group follow each other, only the last one counts.
const GROUPS: [&[&str]; 4] = [&["pause", "resume"], &["seek"], &["volume"], &["status"]];

struct Asked {
    action: Vec<String>,
    /// Gets what the player says then, or `None` when a later command took its place.
    done: Done,
}

impl Asked {
    fn replaces(&self, before: &Asked) -> bool {
        GROUPS.iter().any(|group| [self, before].iter().all(|it| group.contains(&it.action[0].as_str())))
    }
}

#[derive(Default)]
pub struct Controls {
    worker: Option<Sender<Asked>>,
    /// How many commands have no answer yet.
    waiting: usize,
    /// What the last message said that a command failed with.
    pub error: String,
}

impl Controls {
    /// Whether the player still has something to do, so that what it says may be old.
    pub fn is_waiting(&self) -> bool {
        self.waiting > 0
    }
}

impl Shared {
    /// `musicctl player ACTION`.
    pub fn control(&mut self, ui: &Ui<'_>, action: Vec<String>) {
        let (sender, waker, heard) = (self.sender.clone(), ui.waker(), self.heard);
        let asks = action == ["status"];
        let done: Done = Box::new(move |result| {
            let _ = sender.send(Box::new(move |model, ui| model.controlled(ui, result, heard, asks)));
            waker.wake();
        });
        self.controls.waiting += 1;
        let client = &self.client;
        let worker = self.controls.worker.get_or_insert_with(|| {
            let (worker, inbox) = channel();
            let client = client.clone();
            std::thread::spawn(move || {
                carry_out(&inbox, |action| {
                    client.command(&[args!["player"], action].concat())?.data_or_problem()
                });
            });
            worker
        });
        let _ = worker.send(Asked { action, done });
    }
}

impl Shared {
    /// Says why the player did not do it, with a button for what helps.
    pub(super) fn player_failed(&mut self, ui: &mut Ui<'_>, why: Problem) {
        let toast = message(ui, &why.text).danger().key(PLAYER);
        if let Some((name, command)) = self.remedy(why.action) {
            toast.action(name, command);
        }
        self.controls.error = why.text;
    }
}

impl Model {
    fn controlled(
        &mut self,
        ui: &mut Ui<'_>,
        result: Option<Result<Playback, Problem>>,
        heard: u64,
        asks: bool,
    ) {
        self.shared.controls.waiting -= 1;
        let newest = !self.shared.controls.is_waiting();
        match result {
            Some(Ok(_)) if newest && self.shared.heard != heard => self.shared.control(ui, args!["status"]),
            Some(Ok(playback)) if newest => self.playback(ui, playback),
            Some(Err(error)) => {
                self.shared.player_failed(ui, error);
                if !asks {
                    self.shared.control(ui, args!["status"]);
                }
            }
            _ => {}
        }
    }
}

fn carry_out(inbox: &Receiver<Asked>, command: impl Fn(Vec<String>) -> Result<Playback, Problem>) {
    let mut next = None;
    while let Some(Asked { action, done }) = next.take().or_else(|| inbox.recv().ok()) {
        let asked = Asked { action, done };
        next = inbox.try_recv().ok();
        let replaced = next.as_ref().is_some_and(|next| next.replaces(&asked));
        (asked.done)((!replaced).then(|| command(asked.action)));
    }
}

#[cfg(test)]
mod tests {
    use std::cell::RefCell;

    use super::*;

    #[test]
    fn commands_keep_their_order_and_the_last_of_a_group_counts() {
        let (sender, inbox) = channel();
        let (answered, answers) = channel();
        for line in ["pause", "resume", "pause", "next", "next", "seek 10", "seek 20", "volume 5", "seek 30"]
        {
            let answered = answered.clone();
            let done: Done = Box::new(move |result| answered.send(result.is_some()).unwrap());
            sender.send(Asked { action: line.split(' ').map(str::to_owned).collect(), done }).unwrap();
        }
        drop(sender);
        let calls = RefCell::new(vec![]);
        carry_out(&inbox, |action| {
            calls.borrow_mut().push(action.join(" "));
            Ok(Playback::default())
        });
        assert_eq!(*calls.borrow(), ["pause", "next", "next", "seek 20", "volume 5", "seek 30"]);
        assert_eq!(answers.try_iter().filter(|said| !said).count(), 3, "each one gets an answer");
    }
}
