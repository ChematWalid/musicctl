//! What the keys do, whatever page is shown.

use std::time::Duration;

use cpui::{Key, KeyCode, Shortcut, Ui};

use super::Gui;
use crate::components::own_keys::begin_frame;
use crate::components::player_bar::{PlayerEvent, next_repeat, next_shuffle};
use crate::components::shortcut_list::SHORTCUTS;
use crate::nav::{Command, Page, keymap};
use crate::state::asked::PlaylistAction;
use crate::state::library::Source;
use crate::state::model::Model;
use crate::state::player::Player;
use crate::state::sorting::Order;

/// What Shift with an arrow skips, in seconds, and Ctrl with an arrow changes the volume by.
const SKIP: f64 = 10.0;
const VOLUME: f64 = 5.0;

/// Presses that follow each other faster than this come from a key that is held: nobody taps so fast. CPUI does not
/// say which it is.
const REPEATS: Duration = Duration::from_millis(90);

/// These also work while a row or a button has the keyboard, on pages about music.
const OVER_WIDGETS: [Command; 7] = [
    Command::PlayPause,
    Command::Next,
    Command::Previous,
    Command::Forward,
    Command::Rewind,
    Command::Louder,
    Command::Quieter,
];

const PLAYER: [Command; 5] =
    [Command::Stop, Command::Mute, Command::Shuffle, Command::Repeat, Command::UpNext];

/// What the keys of the last frame leave behind.
#[derive(Default)]
pub struct Keys {
    /// When Space came last.
    space: Option<Duration>,
    /// Whether that was too soon after the one before for a finger.
    fast: bool,
}

impl Gui {
    /// Does what the keys ask for. Before anything is drawn: widgets no longer see what is taken here.
    pub(super) fn keys(&mut self, ui: &mut Ui<'_>) {
        // Somebody types, or a menu or a dialog is open.
        let kept = begin_frame();
        let first = !kept && self.page.is_about_music();
        for command in OVER_WIDGETS {
            let pressed = (first && take(ui, command)) || ui.action(command);
            // Space, which is also in a menu that the mouse opened, where nothing has the keyboard yet.
            let space = pressed && command == Command::PlayPause && ui.input().text.contains(' ');
            if !pressed || (space && (kept || self.is_held(ui))) {
                continue;
            }
            if space && self.page == Page::Year && !self.player.now.has_song() {
                // There is nothing to play or pause: the next chapter.
                self.model.year.step(false);
            } else {
                self.on_player_key(ui, command);
            }
        }
        for command in PLAYER {
            if ui.action(command) {
                self.on_player_key(ui, command);
            }
        }
        // How `?` is typed depends on the layout.
        if ui.action(Command::Help) || (first && ui.input().text == "?") {
            ui.open_dialog(SHORTCUTS);
        }
        if !kept {
            self.list_keys(ui);
        }
        self.commands(ui);
        self.follow_commands(ui);
    }

    /// Whether this is Space, still held. That is known from the second fast repeat on, and the two before it undo each
    /// other: so a held key pauses once, and none that is pressed is ever lost.
    fn is_held(&mut self, ui: &Ui<'_>) -> bool {
        let now = ui.elapsed();
        let before = self.keys.space.replace(now);
        let fast = before.is_some_and(|before| now.saturating_sub(before) < REPEATS);
        std::mem::replace(&mut self.keys.fast, fast) && fast
    }

    fn on_player_key(&mut self, ui: &mut Ui<'_>, command: Command) {
        if let Some(event) = player_event(ui, &self.model.player, command) {
            self.on_player(ui, event);
        }
    }

    /// The keys for the songs of a list.
    fn list_keys(&mut self, ui: &mut Ui<'_>) {
        if self.page != Page::Tracks {
            return;
        }
        let Model { shared, browse, search, .. } = &mut self.model;
        if ui.action(Command::Clear) {
            self.tracks.step_back(ui, shared, browse, search);
        }
        if search.is_on(browse) {
            return; // the list is not seen
        }
        if ui.action(Command::SelectAll) {
            self.tracks.select_all(browse);
        }
        if ui.action(Command::Remove) && !shared.editing {
            browse.remove(ui, shared);
        }
        if ui.action(Command::Rename)
            && let Source::Playlist(name) = browse.source.clone()
        {
            self.model.on_playlist(ui, &name, PlaylistAction::Rename);
        }
    }

    fn commands(&mut self, ui: &mut Ui<'_>) {
        // As pressed: what has the focus, such as an entry of the sidebar, may take the arrow for itself.
        let pressed = &ui.input().shortcuts;
        let pressed = keymap().keys(Command::Back).any(|key| pressed.contains(&key));
        if pressed || ui.action(Command::Back) || ui.back_pressed() {
            self.back(ui);
        }
        if ui.action(Command::Like) {
            self.like_playing(ui);
        }
        if ui.action(Command::Undo) {
            let Model { shared, queue, suggestions, .. } = &mut self.model;
            shared.undo(ui, queue, suggestions);
        }
        if ui.action(Command::Details) && self.page == Page::Tracks {
            self.tracks.toggle_details(ui, &self.model.shared, &mut self.model.browse);
        }
        if ui.action(Command::OwnOrder) && matches!(self.browse.source, Source::Playlist(_)) {
            self.browse.set_order(Order::default());
        }
        if ui.action(Command::NextPreview) {
            self.model.suggestions.preview_next(ui, &mut self.model.shared);
        }
    }
}

/// Whether a key of `command` was pressed. Takes it from the widgets.
fn take(ui: &mut Ui<'_>, command: Command) -> bool {
    let map = keymap();
    let Some(key) = map.keys(command).find(|key| ui.input().shortcuts.contains(key)) else { return false };
    let KeyCode::Named(named) = key.key else { return false };
    ui.take_key(named);
    // What it is in a text, which is another key to CPUI.
    if key == Shortcut::command(Key::Right) || key == Shortcut::command(Key::Left) {
        ui.take_key(if named == Key::Right { Key::WordRight } else { Key::WordLeft });
    }
    true
}

/// What `command` is to the player; `None` if that cannot be done now.
fn player_event(ui: &Ui<'_>, player: &Player, command: Command) -> Option<PlayerEvent> {
    let now = &player.now;
    let runs = now.player.is_some();
    let skip = |by: f64| {
        let end = now.duration.filter(|_| now.can_seek != Some(false))?;
        Some(PlayerEvent::Seek((player.position(ui)? + by).clamp(0.0, end)))
    };
    let turn = |by: f64| Some(PlayerEvent::Volume((now.volume.filter(|_| runs)? + by).clamp(0.0, 100.0)));
    match command {
        Command::PlayPause => Some(PlayerEvent::Toggle),
        Command::Next => (runs && now.has_next != Some(false)).then_some(PlayerEvent::Next),
        Command::Previous => runs.then_some(PlayerEvent::Previous),
        Command::Stop => runs.then_some(PlayerEvent::Stop),
        Command::Forward => skip(SKIP),
        Command::Rewind => skip(-SKIP),
        Command::Louder => turn(VOLUME),
        Command::Quieter => turn(-VOLUME),
        Command::Mute => now.muted.filter(|_| runs).map(|muted| PlayerEvent::Mute(!muted)),
        Command::Shuffle => next_shuffle(now).map(PlayerEvent::Shuffle),
        Command::Repeat => next_repeat(now).map(PlayerEvent::Repeat),
        Command::UpNext => now.has_song().then_some(PlayerEvent::UpNext),
        _ => None,
    }
}
