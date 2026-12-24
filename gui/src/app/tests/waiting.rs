//! What lacks a program offers to install it, and then goes on by itself.

use super::features::{answer, until, until_called};
use super::*;

const INSTALL: &str = "setup --install spotdl";

/// musicctl answers to `line` that spotDL is missing, which it can install.
fn without_spotdl(client: &Fake, line: &str) {
    let missing = json!({"ok": false, "data": null, "meta": {"warnings": [], "needs": "spotdl"},
        "error": {"type": "ProgramMissingError", "message": "spotDL is not installed.", "exit_code": 1,
                  "action": "install_programs"}});
    client.answers.lock().unwrap().insert(0, (line.into(), missing));
    let steps = ["winget install --id astral-sh.uv", "uv tool install spotdl"];
    answer(
        client,
        "setup --programs",
        json!([{"name": "mpv", "state": "installed"},
        {"name": "spotdl", "title": "spotDL", "state": "needed", "steps": steps, "brings": "uv"}]),
    );
}

fn installs(client: &Fake, problem: &str) {
    let (ok, data) = (problem.is_empty(), json!([{"name": "spotdl", "problem": problem}]));
    let error = if ok { Value::Null } else { json!({"type": "ExitCode", "message": "", "exit_code": 1}) };
    let result = json!({"ok": ok, "data": data, "error": error, "meta": {"warnings": []}});
    client.answers.lock().unwrap().insert(0, (INSTALL.into(), result));
}

fn without_mpv(client: &Fake) {
    let missing = json!({"ok": false, "data": null, "meta": {"warnings": [], "needs": "mpv"},
        "error": {"type": "NoPlayerError", "message": "No player is installed.", "exit_code": 2,
                  "action": "install_programs"}});
    client.answers.lock().unwrap().insert(0, ("play ".into(), missing));
}

fn asks(harness: &Harness<Gui>) -> bool {
    harness.find(Role::Button, "Not now").is_some()
}

fn song(harness: &Harness<Gui>) -> String {
    harness.get(Role::TextInput, "Song").node.value().unwrap_or_default().to_owned()
}

/// “Add a song” in Discover, with a link and a playlist.
fn add_a_link(harness: &mut Harness<Gui>, link: &str) {
    harness.app.page = Page::Discover;
    harness.settle();
    harness.click(Role::Tab, "Add a song");
    harness.settle();
    harness.click(Role::TextInput, "Song");
    harness.type_text(link);
    harness.click(Role::ComboBox, "Playlist");
    harness.settle();
    harness.click(Role::ListBoxOption, "Mix");
    harness.settle();
    harness.click(Role::Button, "Add");
}

#[test]
fn a_login_goes_on_when_spotdl_is_installed() {
    let (client, mut harness) = start();
    answer(&client, "auth status", json!([{"service": "spotify", "state": "disconnected"}]));
    without_spotdl(&client, "auth spotify --start");
    harness.app.page = Page::Settings;
    harness.app.settings.show_accounts();
    until(&mut harness, "For your Liked Songs and private playlists.");
    harness.settle();
    harness.click(Role::Button, "Log in to Spotify");
    until(&mut harness, "“Log in to Spotify” needs spotDL, and goes on by itself when it is installed.");
    assert!(shows(&harness, "It brings uv, which it needs."));
    assert!(!calls(&client).iter().any(|line| line == INSTALL), "nobody has agreed yet");

    installs(&client, "");
    answer(&client, "auth spotify --start", json!({"url": "https://accounts.spotify.com/x"}));
    harness.click(Role::Button, "Install spotDL");
    until_called(&client, &mut harness, INSTALL);
    until(&mut harness, "https://accounts.spotify.com/x");
    assert!(!asks(&harness));
}

#[test]
fn a_link_is_downloaded_after_a_second_try_and_nothing_is_typed_twice() {
    let (client, mut harness) = start();
    let link = "https://open.spotify.com/track/1";
    without_spotdl(&client, "add ");
    add_a_link(&mut harness, link);
    draw_until(&mut harness, "the question", asks);
    installs(&client, "winget: There is no internet.");
    harness.click(Role::Button, "Install spotDL");
    until(&mut harness, "winget: There is no internet.");
    assert!(harness.find(Role::Button, "Copy uv tool install spotdl").is_some());

    installs(&client, "");
    answer(&client, "add ", json!({"file": "Song.mp3"}));
    calls(&client);
    harness.settle();
    harness.click(Role::Button, "Try again");
    let add = format!("add --playlist=Mix -- {link}");
    let ran = until_called(&client, &mut harness, &add);
    assert_eq!(ran.iter().filter(|line| [INSTALL, &add].contains(&line.as_str())).count(), 2);
    draw_until(&mut harness, "an empty field for the next song", |harness| song(harness).is_empty());
}

#[test]
fn not_now_gives_back_what_was_typed_and_says_nothing() {
    for escape in [false, true] {
        let (client, mut harness) = start();
        without_spotdl(&client, "add ");
        add_a_link(&mut harness, "https://open.spotify.com/track/1");
        draw_until(&mut harness, "the question", asks);
        harness.settle();
        if escape {
            harness.key(cpui::Key::Escape);
        } else {
            harness.click(Role::Button, "Not now");
        }
        draw_until(&mut harness, "the link", |harness| !song(harness).is_empty());
        harness.settle();
        assert_eq!(song(&harness), "https://open.spotify.com/track/1");
        assert!(!asks(&harness) && !shows(&harness, "Problems: "));
        assert!(!calls(&client).iter().any(|line| line == INSTALL));
    }
}

/// On a Linux where only the system can install uv, for example: the message leads to the commands, as before.
#[test]
fn where_only_the_user_can_install_it_nothing_is_asked() {
    let (client, mut harness) = start();
    without_spotdl(&client, "add ");
    answer(&client, "setup --programs", json!([{"name": "spotdl", "state": "impossible"}]));
    add_a_link(&mut harness, "https://open.spotify.com/track/1");
    until(&mut harness, "spotDL is not installed.");
    assert!(!asks(&harness));
}

#[test]
fn what_the_gui_does_by_itself_asks_nobody() {
    let (client, mut harness) = start();
    without_spotdl(&client, "recommend --refresh-cache");
    let section = json!({"id": "recommended", "title": "Recommended songs", "kind": "recommendations",
        "reason": "", "made": null, "asks": false, "items": []});
    answer(
        &client,
        "home",
        json!({"greeting": "Good evening", "songs": 3, "plays": 3, "sections": [section]}),
    );
    harness.app.model.home.reload();
    harness.app.page = Page::Home;
    until_called(&client, &mut harness, "recommend --refresh-cache");
    harness.settle();
    assert!(!asks(&harness));
}

#[test]
fn the_question_fits_in_every_window() {
    let themes = [("light", crate::theme::light as fn(_) -> _), ("dark", crate::theme::dark)];
    for (name, theme) in themes {
        for (size, (w, h), text) in [("small", (900, 480), 1.0), ("large-text", (1200, 760), 1.5)] {
            let (client, mut harness) = start();
            harness.ctx.set_theme(cpui::Theme { motion: 0.0, ..theme(Default::default()) });
            harness.ctx.set_system_text_scale(text);
            harness.resize(w, h);
            without_spotdl(&client, "add ");
            installs(&client, "winget: There is no internet.");
            add_a_link(&mut harness, "https://open.spotify.com/track/1");
            draw_until(&mut harness, "the question", asks);
            harness.settle();
            picture(&harness, &format!("program-1-{name}-{size}"));
            harness.click(Role::Button, "Install spotDL");
            until(&mut harness, "winget: There is no internet.");
            harness.settle();
            picture(&harness, &format!("program-2-{name}-{size}"));
            let again = harness.get(Role::Button, "Try again").rect();
            assert!(again.y + again.h <= h as f32 && again.x + again.w <= w as f32, "{size}: {again:?}");
            harness.click(Role::Button, "Not now");
            harness.settle();
            picture(&harness, &format!("program-3-{name}-{size}"));
            assert_eq!(song(&harness), "https://open.spotify.com/track/1");
        }
    }
}

#[test]
fn a_song_plays_when_mpv_is_installed() {
    let (client, mut harness) = start();
    without_mpv(&client);
    let steps = ["winget install --id shinchiro.mpv"];
    answer(
        &client,
        "setup --programs",
        json!([{"name": "mpv", "title": "mpv", "state": "needed", "steps": steps}]),
    );
    calls(&client);
    harness.click(Role::Button, "Play");
    until(&mut harness, "“Play music” needs mpv, and goes on by itself when it is installed.");
    harness.settle();
    let first = calls(&client)[0].clone();
    client.answers.lock().unwrap().retain(|(start, _)| start != "play ");
    answer(&client, "setup --install mpv", json!([{"name": "mpv", "problem": ""}]));
    harness.click(Role::Button, "Install mpv");
    let ran = until_called(&client, &mut harness, &first);
    assert_eq!(ran.iter().filter(|line| ["setup --install mpv", &first].contains(&line.as_str())).count(), 2);
    assert_eq!(harness.app.page, Page::Tracks);
}

/// A list of songs of which one needed spotDL: the others are there already, and that is told.
#[test]
fn not_now_still_tells_what_was_done() {
    let (client, mut harness) = start();
    let row = json!({"row": 2, "song": "https://open.spotify.com/track/1", "why": "spotdl is not installed.",
        "artist": "", "title": "", "choices": []});
    let partly = json!({"ok": false, "data": {"processed": 1, "errors": 1, "items": [], "failed": [row]},
        "meta": {"warnings": [], "needs": "spotdl"},
        "error": {"type": "ExitCode", "message": "", "exit_code": 1, "action": ""}});
    without_spotdl(&client, "batch");
    client.answers.lock().unwrap().insert(0, ("batch".into(), partly));
    let songs = json!([{"title": "One"}, {"url": "https://open.spotify.com/track/1"}]);
    harness.app.shared.send(Box::new(move |model, ui| {
        model.shared.download_songs(ui, &songs, "Mix", "Download songs into Mix".into(), |_| {});
    }));
    draw_until(&mut harness, "the question", asks);
    harness.settle();
    harness.click(Role::Button, "Not now");
    draw_until(&mut harness, "the song that is missing", |harness| {
        !harness.app.shared.refusals.list.is_empty()
    });
}

/// A broken program, for example: the setup finds it, and the command cannot use it.
#[test]
fn what_is_there_and_still_missing_ends_with_its_error() {
    let there = json!([{"name": "spotdl", "state": "installed"}, {"name": "mpv", "state": "installed"}]);
    let ends = |client: &Fake, harness: &mut Harness<Gui>, command: &str, why: &str| {
        until(harness, why);
        for _ in 0..30 {
            harness.settle();
            std::thread::sleep(Duration::from_millis(5));
        }
        let runs = calls(client).iter().filter(|line| line.starts_with(command)).count();
        assert_eq!(runs, 2, "{command}");
        assert!(!asks(harness));
    };

    let (client, mut harness) = start();
    without_spotdl(&client, "add ");
    answer(&client, "setup --programs", there.clone());
    add_a_link(&mut harness, "https://open.spotify.com/track/1");
    ends(&client, &mut harness, "add ", "spotDL is not installed.");
    assert!(harness.find(Role::Button, "Show the programs").is_some());

    let (client, mut harness) = start();
    without_spotdl(&client, "auth spotify --start");
    answer(&client, "setup --programs", there.clone());
    answer(&client, "auth status", json!([{"service": "spotify", "state": "disconnected"}]));
    harness.app.page = Page::Settings;
    harness.app.settings.show_accounts();
    until(&mut harness, "For your Liked Songs and private playlists.");
    harness.settle();
    harness.click(Role::Button, "Log in to Spotify");
    ends(&client, &mut harness, "auth spotify --start", "spotDL is not installed.");

    let (client, mut harness) = start();
    without_mpv(&client);
    answer(&client, "setup --programs", there);
    calls(&client);
    for _ in 0..2 {
        harness.app.shared.error = None;
        harness.settle();
        harness.click(Role::Button, "Play");
        ends(&client, &mut harness, "play ", "No player is installed.");
    }
}
