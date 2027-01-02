//! Shuffle and repeat: a click goes to the next mode, a right click shows all of them.

use cpui::{IconName, Rect, Response, Theme, Ui};

use super::PlayerEvent;
use crate::components::menus::{Menu, Spot, menu_on};
use crate::nav::{Command, with_key};
use crate::state::client::{Playback, Repeat, Shuffle};
use crate::theme::size;

struct Mode<M> {
    mode: M,
    icon: IconName,
    /// In the menu.
    name: &'static str,
    /// That it is on.
    state: &'static str,
    /// What a click on the button before it is for.
    click: &'static str,
}

const SHUFFLES: [Mode<Shuffle>; 3] = [
    Mode {
        mode: Shuffle::Off,
        icon: IconName::Shuffle,
        name: "Shuffle off",
        state: "Shuffle is off",
        click: "to turn shuffle off",
    },
    Mode {
        mode: Shuffle::On,
        icon: IconName::Shuffle,
        name: "Shuffle",
        state: "Shuffle is on",
        click: "to shuffle",
    },
    Mode {
        mode: Shuffle::Smart,
        icon: IconName::Sparkle,
        name: "Smart shuffle",
        state: "Smart shuffle is on",
        click: "for smart shuffle, which prefers songs you have not heard lately",
    },
];

const REPEATS: [Mode<Repeat>; 3] = [
    Mode {
        mode: Repeat::Off,
        icon: IconName::Repeat,
        name: "Repeat off",
        state: "Repeat is off",
        click: "to turn repeat off",
    },
    Mode {
        mode: Repeat::All,
        icon: IconName::Repeat,
        name: "Repeat all songs",
        state: "All songs repeat",
        click: "to repeat all songs",
    },
    Mode {
        mode: Repeat::One,
        icon: IconName::Repeat,
        name: "Repeat this song",
        state: "This song repeats",
        click: "to repeat this song",
    },
];

/// Those that the player has, and the one that is on.
fn shuffles(now: &Playback) -> (Vec<&'static Mode<Shuffle>>, Option<Shuffle>) {
    let mut modes: Vec<_> = SHUFFLES.iter().filter(|it| now.shuffle_modes.contains(&it.mode)).collect();
    let present = now.shuffle.filter(|_| !modes.is_empty());
    if modes.is_empty() {
        modes.extend(&SHUFFLES);
    }
    (modes, present)
}

/// The one after `present`; a mode of a newer server is none of them, and leads to the first.
fn after<'a, M: PartialEq>(modes: &[&'a Mode<M>], present: Option<M>) -> &'a Mode<M> {
    let place = present.and_then(|present| modes.iter().position(|it| it.mode == present));
    modes[place.map_or(0, |place| (place + 1) % modes.len())]
}

/// What a click on the button leads to; `None` if the player has no modes.
pub fn next_shuffle(now: &Playback) -> Option<Shuffle> {
    let (modes, present) = shuffles(now);
    present.map(|present| after(&modes, Some(present)).mode)
}

/// See [`next_shuffle`].
pub fn next_repeat(now: &Playback) -> Option<Repeat> {
    now.repeat.map(|present| after(&REPEATS.each_ref(), Some(present)).mode)
}

pub fn shuffle(ui: &mut Ui<'_>, now: &Playback) -> Option<PlayerEvent> {
    let (modes, present) = shuffles(now);
    let on = !matches!(present, None | Some(Shuffle::Off));
    let look = Look {
        name: "Shuffle mode",
        command: Command::Shuffle,
        refusal: refusal(now, "shuffle"),
        on,
        mark: "",
    };
    button(ui, &look, &modes, present).map(PlayerEvent::Shuffle)
}

pub fn repeat(ui: &mut Ui<'_>, now: &Playback) -> Option<PlayerEvent> {
    let on = !matches!(now.repeat, None | Some(Repeat::Off));
    let mark = if now.repeat == Some(Repeat::One) { "1" } else { "" };
    let look =
        Look { name: "Repeat mode", command: Command::Repeat, refusal: refusal(now, "repeat"), on, mark };
    button(ui, &look, &REPEATS.each_ref(), now.repeat).map(PlayerEvent::Repeat)
}

/// Why there is no mode to choose.
fn refusal(now: &Playback, what: &str) -> String {
    match &now.player {
        Some(player) => format!("{player} cannot {what}"),
        None => "Nothing is playing".into(),
    }
}

struct Look<'a> {
    /// What it is called when the mode is not known.
    name: &'a str,
    /// What does the same as a click.
    command: Command,
    refusal: String,
    on: bool,
    /// Written on the icon.
    mark: &'a str,
}

fn button<M: Copy + PartialEq>(
    ui: &mut Ui<'_>,
    look: &Look<'_>,
    modes: &[&Mode<M>],
    present: Option<M>,
) -> Option<M> {
    let place = present.and_then(|present| modes.iter().position(|it| it.mode == present));
    let next = after(modes, present);
    let state = place.map_or(look.name, |place| modes[place].state);
    let icon = modes[place.unwrap_or_default()].icon;
    let tip = match present {
        Some(_) => with_key(&format!("{state}. Click {}", next.click), look.command),
        None => look.refusal.clone(),
    };
    let button =
        lit(ui, look.on, look.mark, |ui| super::icon_button(ui, icon, state, &tip, present.is_some()));
    let mut chosen = button.clicked().then_some(next.mode);
    if present.is_some() {
        chosen = menu(ui, &button, modes, present).or(chosen);
    }
    chosen
}

fn menu<M: Copy + PartialEq>(
    ui: &mut Ui<'_>,
    button: &Response,
    modes: &[&Mode<M>],
    present: Option<M>,
) -> Option<M> {
    let items = || {
        let mut menu = Menu::default();
        for it in modes {
            menu.item(it.name, it.mode).checked(present == Some(it.mode));
        }
        menu
    };
    menu_on(ui, Spot::of(button), items).event
}

/// Draws `button` as what is on, if it is: in the accent colour, with a dot and `mark`.
pub(super) fn lit(
    ui: &mut Ui<'_>,
    on: bool,
    mark: &str,
    button: impl FnOnce(&mut Ui<'_>) -> Response,
) -> Response {
    let side = ui.theme().control_height_lg;
    ui.stack().size(side, side).children(|ui| {
        let t = ui.theme();
        let shown = Theme { foreground: if on { t.accent } else { t.foreground }, ..t };
        let button = ui.with_theme(shown, button);
        if on {
            sign(ui, mark);
        }
        button
    })
}

/// A dot below the icon, as colour alone does not tell everyone that it is on, and `mark` beside it.
fn sign(ui: &mut Ui<'_>, mark: &str) {
    let side = ui.theme().control_height_lg;
    ui.canvas(side, side).pointer_events_none().paint(|p| {
        let accent = p.theme().accent;
        let dot = size::MODE_DOT;
        p.rounded(Rect::new((side - dot) / 2.0, side - dot - size::MODE_INSET, dot, dot), dot / 2.0, accent);
        if !mark.is_empty() {
            p.text(
                cpui::Font::ui(size::MODE_MARK).bold(),
                (side - size::MODE_MARK - size::MODE_INSET, size::MODE_INSET),
                mark,
                accent,
            );
        }
    });
}
