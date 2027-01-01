//! The guide for a new library: one question on each page. Every answer is carried out at once, so that nothing
//! is lost when the window closes.

use cpui::{Button, Element, FileDialog, IconName, Ui};

use crate::args;
use crate::components::back_button::back_button;
use crate::components::loaded::loaded;
use crate::components::notice_line::notice_line;
use crate::components::setup::add_songs::{AddSongs, add_songs};
use crate::components::setup::choices::{choices, is_on};
use crate::components::setup::folders::WAITS;
use crate::components::setup::likes::{LikeEvent, likes};
use crate::components::setup::programs::{ProgramEvent, programs};
use crate::nav::{Command, Page};
use crate::screens::settings::accounts;
use crate::state::accounts::Accounts;
use crate::state::asked::Wish;
use crate::state::picked::copy;
use crate::state::setup::{ADD, Found, LOOK, Setup};
use crate::state::shared::Shared;
use crate::state::taste::{FIND_ARTIST, add_artist, toggle};
use crate::state::updates::MODE;
use crate::text::{bytes, count_tracks};
use crate::theme::{DISPLAY, size, space, text};

/// What a page changes.
struct Around<'a> {
    setup: &'a mut Setup,
    accounts: &'a mut Accounts,
}

type Draw = fn(&mut Ui<'_>, &mut Shared, &mut Around<'_>, &Found);

/// The pages in their order. For another question, add a line.
const STEPS: [(&str, Draw); 8] = [
    ("Welcome to Tarab", welcome),
    ("Where should your music go?", folder),
    ("Do you have songs already?", songs),
    ("What Tarab needs", needs),
    ("Your playlists", playlists),
    ("What do you like?", tastes),
    ("Your choice", wishes),
    ("Your music is ready", done),
];

/// The page about programs.
pub const PROGRAMS: usize = 3;

/// The page that adds songs.
pub const SONGS: usize = 2;

/// The page about what the user likes.
pub const TASTE: usize = 5;

/// The page at the end.
pub const LAST: usize = STEPS.len() - 1;

/// What was found is not borrowed: a page changes the rest of the setup.
pub fn show(ui: &mut Ui<'_>, shared: &mut Shared, setup: &mut Setup, accounts: &mut Accounts) {
    setup.read(ui, shared);
    let step = setup.step.min(LAST);
    let (title, draw) = STEPS[step];
    let mut alone = false;
    let quiet = step == PROGRAMS && setup.can_play_wanted();
    ui.row().fill().justify_center().children(|ui| {
        ui.column().fill().max_w(size::FORM).gap(space::LARGE).children(|ui| {
            ui.row().gap(space::SMALL).items_center().children(|ui| {
                back_button(ui, shared.here.back.as_deref());
                ui.text(format_args!("Step {} of {}", step + 1, STEPS.len())).muted().text_sm();
            });
            ui.title(title).font(DISPLAY).font_bold().text_size(text::DISPLAY_SMALL);
            ui.key(step, |ui| {
                ui.scroll().fill().gap(space::LARGE).pr(space::MEDIUM).children(|ui| {
                    loaded(ui, &setup.now, |_, _| {});
                    let Some(found) = setup.now.value.clone() else { return };
                    draw(ui, shared, &mut Around { setup: &mut *setup, accounts }, &found);
                });
            });
            alone = steps(ui, &mut setup.step, step, quiet);
        });
    });
    if alone {
        shared.later(ui, |model, _| {
            (model.setup.without_guide, model.page) = (true, Page::Home);
        });
    }
}

/// Next and back; on the first page, also the way out: returns whether the user does without the guide. At the left: messages come up at the right.
///
/// With `quiet`, the page itself has the button to go on with.
fn steps(ui: &mut Ui<'_>, place: &mut usize, step: usize, quiet: bool) -> bool {
    let mut alone = false;
    ui.row().w_fill().gap(space::SMALL).items_center().children(|ui| {
        if step + 1 < STEPS.len() {
            let name = if step == 0 { "Set up" } else { "Next" };
            let next = ui.button(name).large();
            if (if quiet { next.outline() } else { next.primary() }).clicked() {
                *place = step + 1;
            }
        }
        if step == 0 {
            alone = ui.button("I will do it myself").ghost().large().clicked();
        } else if ui.button("Previous step").ghost().large().clicked() {
            *place = step - 1;
        }
    });
    alone
}

fn welcome(ui: &mut Ui<'_>, _: &mut Shared, _: &mut Around<'_>, _: &Found) {
    let about = "A few questions, and your music is ready. Each can be skipped, and everything can be changed \
                 later in Settings.";
    ui.text(about).w_fill();
}

fn folder(ui: &mut Ui<'_>, shared: &mut Shared, _: &mut Around<'_>, found: &Found) {
    let songs = &found.library.songs;
    if !songs.problem.is_empty() {
        ui.alert(&songs.problem).warning().title("Your library is not there");
        return;
    }
    if !found.needed {
        ui.text(format_args!("Your songs are in {}", songs.path)).w_fill().selectable();
        ui.text(format_args!("{} free. They can be moved in Settings, Library.", bytes(songs.free)))
            .muted()
            .w_fill();
        return;
    }
    let suggested = &found.suggested;
    ui.text("Songs and playlists get a folder of their own. This one is a good place:").w_fill();
    ui.text(&suggested.folder).font_medium().w_fill().selectable();
    ui.text(format_args!("{} free", bytes(suggested.free))).muted();
    let busy = shared.jobs.running() > 0;
    if busy {
        ui.text(WAITS).muted().w_fill();
    }
    ui.flow().w_fill().gap(space::SMALL).children(|ui| {
        if ui.button("Use this folder").primary().disabled(busy).clicked() {
            let folder = format!("--folder={}", suggested.folder);
            shared.later(ui, move |model, ui| model.set_up(ui, &[folder]));
        }
        if ui.button("Choose another…").icon(IconName::Folder).outline().disabled(busy).clicked() {
            let dialog = FileDialog::open_folder().title("Where should your music go?");
            shared.choose(ui, dialog, |model, ui, folder| {
                model.set_up(ui, &[format!("--folder={}", folder[0].to_string_lossy())]);
            });
        }
    });
}

fn songs(ui: &mut Ui<'_>, shared: &mut Shared, around: &mut Around<'_>, found: &Found) {
    ui.text("They can come from any folder. Their names are read from their tags.").w_fill();
    show_adding(ui, shared, around.setup, found);
}

/// Adding songs from a folder, for Settings too.
pub fn show_adding(ui: &mut Ui<'_>, shared: &mut Shared, setup: &mut Setup, found: &Found) {
    let busy = shared.jobs.runs(LOOK) || shared.jobs.runs(ADD);
    match add_songs(ui, &found.found, &mut setup.adding, busy) {
        Some(AddSongs::Choose) => {
            let dialog = FileDialog::open_folder().title("Where are the songs?");
            shared.choose(ui, dialog, |model, ui, folder| {
                model.look_for_songs(ui, &folder[0].to_string_lossy());
            });
        }
        Some(AddSongs::Take(look)) => (setup.adding.looked, setup.adding.added) = (Some(look), None),
        Some(AddSongs::Add) => shared.later(ui, |model, ui| model.add_looked(ui)),
        None => {}
    }
}

/// What a program is for that is installed from the guide.
const SETTING_UP: &str = "Setting up Tarab";

fn needs(ui: &mut Ui<'_>, shared: &mut Shared, around: &mut Around<'_>, found: &Found) {
    let mut missing = found.programs.iter().filter(|program| !program.found).peekable();
    let about = if missing.peek().is_none() {
        "All programs that Tarab uses are here."
    } else if missing.all(|program| program.installs) {
        "Some things need other programs, which you can install here. All the rest works without them."
    } else {
        "Some things need other programs. Run their commands one after the other, each in a new terminal, then \
         check again. All the rest works without them."
    };
    ui.text(about).w_fill();
    around.setup.follow_programs(ui);
    if around.setup.can_play_wanted()
        && ui.button("Play what you chose").icon(IconName::Play).primary().large().clicked()
    {
        shared.later(ui, |model, ui| model.play_wanted(ui));
    }
    let installing = shared.waiting.holds(SETTING_UP);
    match programs(ui, &found.programs, around.setup.now.loading, installing) {
        Some(ProgramEvent::Install(name)) => shared.later(ui, |model, ui| {
            model.wait_for_program(ui, name, SETTING_UP.into(), Vec::new(), |model, _, _, _| {
                model.setup.now.reload();
            });
        }),
        Some(ProgramEvent::Copy(command)) => copy(ui, &command, "Copied the command"),
        Some(ProgramEvent::OpenPage(page)) => shared.open_url(ui, page),
        Some(ProgramEvent::CheckAgain) => shared.later(ui, |model, ui| model.check_programs(ui)),
        None => {}
    }
}

fn playlists(ui: &mut Ui<'_>, shared: &mut Shared, around: &mut Around<'_>, _: &Found) {
    let about = "Log in to have your playlists here too, now or later in Settings. “Sync and services” then \
                 downloads them.";
    ui.text(about).w_fill();
    accounts::cards(ui, shared, around.accounts, &["spotify", "ytmusic"], false);
}

fn tastes(ui: &mut Ui<'_>, shared: &mut Shared, around: &mut Around<'_>, found: &Found) {
    let about = "Recommendations start from this until you have played enough songs. It stays on this computer \
                 until you ask for recommendations.";
    ui.text(about).w_fill();
    let looking = shared.jobs.runs(FIND_ARTIST);
    let taste = around.setup.liking.now(&found.taste);
    match likes(ui, &taste, &mut around.setup.liking, looking) {
        Some(LikeEvent::Genre(name)) => {
            shared.later(ui, |model, ui| model.like(ui, |taste| toggle(&mut taste.genres, name)));
        }
        Some(LikeEvent::Artist(name)) => {
            shared.later(ui, |model, ui| model.like(ui, |taste| toggle(&mut taste.artists, name)));
        }
        Some(LikeEvent::Add(name)) => {
            let found = around.setup.liking.found.clone().unwrap_or_default();
            shared.later(ui, move |model, ui| model.like(ui, |taste| add_artist(taste, &name, &found)));
        }
        Some(LikeEvent::Find) => shared.later(ui, |model, ui| model.find_artist(ui)),
        None => {}
    }
}

fn wishes(ui: &mut Ui<'_>, shared: &mut Shared, around: &mut Around<'_>, found: &Found) {
    ui.text("All of this is off until you turn it on.").w_fill();
    if let Some((name, on)) = choices(ui, &found.choices, shared.without_timers, around.setup.now.loading) {
        let option = format!("--{}", name.replace('_', "-"));
        let state = if on { "on" } else { "off" };
        shared.later(ui, move |model, ui| model.set_up(ui, &args![option, state]));
    }
}

fn done(ui: &mut Ui<'_>, shared: &mut Shared, _: &mut Around<'_>, found: &Found) {
    let (songs, likes) = (&found.library.songs, !found.taste.is_empty());
    let words = match songs.items {
        0 => format!("New songs go to {}", songs.path),
        items => format!("{} in {}", count_tracks(items), songs.path),
    };
    ui.text(words).w_fill().selectable();
    let on = found.choices.iter().filter(|choice| choice.on == Some(true));
    for choice in on {
        ui.key(&choice.name, |ui| {
            drop(ui.text(is_on(choice, shared.options.value.as_ref())).muted().w_fill())
        });
    }
    updates(ui, shared);
    ways_on(ui, shared, songs.items == 0, likes);
}

/// Names what Tarab does about newer versions of itself, with the way to change it.
fn updates(ui: &mut Ui<'_>, shared: &mut Shared) {
    let Some(mode) = shared.options.value.as_ref().and_then(|options| options.get(MODE)) else { return };
    let Some(chosen) = mode.offered().into_iter().find(|choice| mode.value == choice.value) else { return };
    let text = format!("Updates: {}", chosen.label);
    if notice_line(ui, &text, "Change", "Change what Tarab does about updates") {
        shared.later(ui, |model, _| model.show_setting(MODE));
    }
}

/// To music that is there, else to music that the user may like: the first of them stands out.
fn ways_on(ui: &mut Ui<'_>, shared: &mut Shared, no_songs: bool, likes: bool) {
    let used = |button: Element<'_, '_, Button>, first: bool| {
        if first { button.primary() } else { button.outline() }.large().clicked()
    };
    ui.flow().w_fill().gap(space::SMALL).children(|ui| {
        if !no_songs && used(ui.button("Play something").icon(IconName::Play), true) {
            shared.play_library(ui);
        }
        if likes && used(ui.button("Find songs that I like").icon(IconName::Sparkle), no_songs) {
            shared.later(ui, |model, _| model.wish = Some(Wish::New));
        }
        if used(ui.button("Add a song").icon(IconName::Download), no_songs && !likes) {
            ui.trigger(Command::AddSong);
        }
        if used(ui.button("Go to Home"), false) {
            shared.later(ui, |model, _| model.page = Page::Home);
        }
    });
    if likes {
        let sends = "“Find songs that I like” tells YouTube Music your genres and artists, and a few songs that you \
                     play. You can listen before you download.";
        ui.text(sends).muted().text_sm().w_fill();
    }
}
