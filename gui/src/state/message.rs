//! Short messages at the end of the page. All of them are made here.
//!
//! They take room instead of covering what is below them, so the GUI draws them itself: CPUI does not tell where its
//! toasts are, nor when one goes. Only a toast is read out by a screen reader when it comes, so each message is one
//! too, outside of what is seen, once somebody can see it.

use std::cell::RefCell;
use std::fmt::Display;
use std::hash::{DefaultHasher, Hash, Hasher};
use std::time::Duration;

use cpui::{Action, Edges, Tone, Ui};

const LASTS: Duration = Duration::from_secs(4);
const LASTS_WITH_ACTION: Duration = Duration::from_secs(8);
/// The toasts for screen readers, with the key of the message.
const SPOKEN: &str = "spoken";
const SPOKEN_FOR: Duration = Duration::from_secs(1);

type Press = Box<dyn Fn(&mut Ui<'_>)>;

thread_local! {
    /// The oldest first. Here, as whoever has a message has only the [`Ui`].
    static MESSAGES: RefCell<Vec<Message>> = const { RefCell::new(Vec::new()) };
}

pub struct Message {
    pub key: u64,
    pub title: String,
    pub description: String,
    pub tone: Tone,
    /// The name of its button, and what that does.
    pub action: Option<(String, Press)>,
    /// `None` stays until it is closed.
    lasts: Option<Duration>,
    /// What is left of that while its time does not run.
    left: Option<Duration>,
    until: Option<Duration>,
    spoken: bool,
}

impl Message {
    /// It does not go while somebody is at it.
    pub fn hold(&mut self) {
        (self.left, self.until) = (self.lasts, None);
    }

    /// Its time `runs` only while somebody can see it and press its button.
    fn count(&mut self, now: Duration, runs: bool) {
        if !runs {
            self.left = self.until.take().map(|until| until.saturating_sub(now)).or(self.left);
        } else if self.until.is_none() {
            self.until = self.left.map(|left| now + left);
        }
    }

    fn speak(&mut self, ui: &mut Ui<'_>) {
        if std::mem::replace(&mut self.spoken, true) {
            return;
        }
        let spoken = ui.toast(&self.title).tone(self.tone).key((SPOKEN, self.key)).duration(SPOKEN_FOR);
        if !self.description.is_empty() {
            spoken.description(&self.description);
        }
    }
}

/// A message that is being made. It is shown when this is dropped.
pub struct Toast<'u, 'a> {
    ui: &'u mut Ui<'a>,
    made: Option<Message>,
}

/// Shows `text`. One with the same key, which is the text unless another is given, is replaced.
pub fn message<'u, 'a>(ui: &'u mut Ui<'a>, text: impl Display) -> Toast<'u, 'a> {
    let title = text.to_string();
    let made = Message {
        key: hash(&title),
        title,
        description: String::new(),
        tone: Tone::Neutral,
        action: None,
        lasts: Some(LASTS),
        left: None,
        until: None,
        spoken: false,
    };
    Toast { ui, made: Some(made) }
}

impl Toast<'_, '_> {
    fn with(mut self, change: impl FnOnce(&mut Message)) -> Self {
        if let Some(made) = &mut self.made {
            change(made);
        }
        self
    }

    pub fn success(self) -> Self {
        self.with(|it| it.tone = Tone::Success)
    }

    pub fn warning(self) -> Self {
        self.with(|it| it.tone = Tone::Warning)
    }

    pub fn danger(self) -> Self {
        self.with(|it| it.tone = Tone::Danger)
    }

    pub fn description(self, text: impl Display) -> Self {
        self.with(|it| it.description = text.to_string())
    }

    /// A button that triggers `action` and closes the message.
    pub fn action<A: Action>(self, name: impl Display, action: A) -> Self {
        self.with(|it| {
            it.action = Some((name.to_string(), Box::new(move |ui| ui.trigger(action))));
            it.lasts = it.lasts.map(|_| LASTS_WITH_ACTION);
        })
    }

    pub fn key(self, key: impl Hash) -> Self {
        self.with(|it| it.key = hash(key))
    }

    /// Keeps it until somebody closes it.
    pub fn persistent(self) -> Self {
        self.with(|it| it.lasts = None)
    }
}

impl Drop for Toast<'_, '_> {
    fn drop(&mut self) {
        let Some(mut made) = self.made.take() else { return };
        made.hold();
        MESSAGES.with_borrow_mut(|all| {
            all.retain(|it| it.key != made.key);
            all.push(made);
        });
        self.ui.request_repaint();
    }
}

fn hash(key: impl Hash) -> u64 {
    let mut hasher = DefaultHasher::new();
    key.hash(&mut hasher);
    hasher.finish()
}

pub fn close_message(ui: &mut Ui<'_>, key: impl Hash) {
    let key = hash(key);
    let closed = MESSAGES.with_borrow_mut(|all| {
        let before = all.len();
        all.retain(|it| it.key != key);
        all.len() < before
    });
    if closed {
        ui.close_toast((SPOKEN, key));
        ui.request_repaint();
    }
}

/// For a window that opens: it has none of another one.
pub fn forget_messages() {
    MESSAGES.take();
}

/// Puts the toasts for screen readers beside what is seen.
pub fn hide_toasts(ui: &mut Ui<'_>) {
    let left = ui.window_size().0;
    ui.set_toast_insets(Edges { left, ..Edges::default() });
}

/// Has the newest messages drawn, as many as there is `room` for. The older ones wait, and `behind` a dialog all do.
///
/// `draw` returns the keys of those that were closed.
pub fn follow_messages(
    ui: &mut Ui<'_>,
    room: usize,
    behind: bool,
    draw: impl FnOnce(&mut Ui<'_>, &mut [Message]) -> Vec<u64>,
) {
    let now = ui.elapsed();
    let mut all = MESSAGES.take();
    all.retain(|it| it.until.is_none_or(|until| until > now));
    let older = all.len().saturating_sub(room);
    for (i, message) in all.iter_mut().enumerate() {
        let is_seen = i >= older && !behind;
        message.count(now, is_seen);
        if is_seen {
            message.speak(ui);
        }
    }
    let closed = draw(ui, &mut all[older..]);
    if !closed.is_empty() {
        all.retain(|it| !closed.contains(&it.key));
        closed.iter().for_each(|key| ui.close_toast((SPOKEN, *key)));
        ui.request_repaint();
    }
    if let Some(next) = all.iter().filter_map(|it| it.until).min() {
        ui.request_repaint_after(next.saturating_sub(now));
    }
    MESSAGES.with_borrow_mut(|came| drop(came.splice(0..0, all)));
}
