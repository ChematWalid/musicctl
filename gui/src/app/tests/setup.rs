//! The guide for a new library, and the folders in Settings.

use super::features::{answer, until, until_called};
use super::*;

/// The step about what the user likes.
pub const TASTE: usize = 5;

fn place(path: &str, items: usize, problem: &str) -> Value {
    json!({"path": path, "exists": problem.is_empty(), "items": items, "size": 3_u64 << 30,
           "free": 200_u64 << 30, "problem": problem})
}

fn program(name: &str, found: bool, steps: &[&str]) -> Value {
    json!({"name": name.to_lowercase(), "title": name, "found": found, "purpose": "playing", "steps": steps, "page": "https://mpv.io/"})
}

fn choice(name: &str, on: Option<bool>, problem: &str) -> Value {
    json!({"name": name, "question": format!("Do {name}?"), "sends": "It stays here.", "on": on, "problem": problem})
}

/// What `tarab setup` says for somebody without a library, or with one of so many `songs`.
pub fn state(songs: usize) -> Value {
    json!({
        "needed": songs == 0,
        "library": {"songs": place("/music/new/Tracks", songs, ""), "playlists": place("/music/new/Playlists", 0, "")},
        "suggested": {"folder": "/music/new", "free": 200_u64 << 30},
        "found": [{"folder": "/music", "songs": 120, "size": 700 << 20}],
        "programs": [program("mpv", true, &[]), program("FFmpeg", false, &["sudo pacman -S ffmpeg"]),
                     program("yt-dlp", false, &["winget install --id astral-sh.uv", "uv tool install yt-dlp"]),
                     program("spotDL", false, &[])],
        "logins": [],
        "choices": [choice("count_plays", None, ""), choice("daily", Some(true), "no timers here")],
        "looked": null, "added": null, "found_artists": null,
        "taste": {"genres": [], "artists": [], "known_genres": ["Jazz", "Pop", "Rock"], "known_artists": []},
    })
}

/// Home without any song, when the setup says `found`.
pub fn start_empty(found: Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, "home", json!({"greeting": "Good evening", "songs": 0, "plays": 0, "sections": []}));
    answer(&client, "setup", found);
    harness.app.model.home.reload();
    harness.app.page = Page::Home;
    wait(&mut harness, |gui| gui.model.setup.now.value.is_some());
    harness.settle();
    (client, harness)
}

/// The player bar has a button of that name too, so it is the other one.
pub fn next(harness: &mut Harness<Gui>, times: usize) {
    for _ in 0..times {
        let name = if harness.app.model.setup.step == 0 { "Set up" } else { "Next" };
        let all = harness.all(Role::Button).into_iter().filter(|it| it.name() == Some(name));
        let first = all.min_by(|a, b| a.rect().y.total_cmp(&b.rect().y)).unwrap().center();
        harness.click_at(first);
        harness.settle();
    }
}

#[test]
fn the_guide_installs_a_program_itself() {
    let mut found = state(0);
    found["programs"] = json!([program("mpv", false, &["winget install --id shinchiro.mpv"])]);
    found["programs"][0]["installs"] = true.into();
    let (client, mut harness) = start_empty(found);
    let steps = ["powershell -Command x", "winget install --id shinchiro.mpv"];
    answer(
        &client,
        "setup --programs",
        json!([{"name": "mpv", "title": "mpv", "state": "needed", "steps": steps, "brings": "winget"}]),
    );
    harness.app.model.setup.step = 3;
    harness.settle();
    picture(&harness, "setup-3-installs");
    assert!(shows(
        &harness,
        "Some things need other programs, which you can install here. All the rest works without them."
    ));
    assert!(harness.find(Role::Button, "Copy winget install --id shinchiro.mpv").is_none());
    harness.click(Role::Button, "Install mpv");
    until(&mut harness, "It brings winget, which it needs.");
    let mut there = state(0);
    there["programs"] = json!([program("mpv", true, &[])]);
    answer(&client, "setup", there);
    answer(&client, "setup --install mpv", json!([{"name": "mpv", "problem": ""}]));
    harness.click_at(
        harness.all(Role::Button).into_iter().rfind(|it| it.name() == Some("Install mpv")).unwrap().center(),
    );
    until_called(&client, &mut harness, "setup --install mpv");
    until(&mut harness, "All programs that Tarab uses are here.");
}

/// The button is off until then.
#[test]
fn a_new_user_is_led_to_a_library() {
    let (client, mut harness) = start_empty(state(0));
    assert_eq!(harness.app.page, Page::Setup);
    picture(&harness, "setup-0");
    calls(&client);
    next(&mut harness, 1);
    picture(&harness, "setup-1");
    assert!(shows(&harness, "200.0 GB free"));
    harness.click(Role::Button, "Use this folder");
    until_called(&client, &mut harness, "setup --folder=/music/new");

    next(&mut harness, 1);
    harness.click(Role::Button, "Take the songs in /music");
    harness.settle();
    picture(&harness, "setup-2");
    assert!(shows(&harness, "120 songs (0.7 GB) in /music"));
    harness.click(Role::RadioButton, "Leave them where they are");
    answer(
        &client,
        "library add",
        json!({"added": 117, "doubles": ["a", "b"], "failed": ["c.mp3: it is broken"]}),
    );
    harness.click(Role::Button, "Add 120 songs");
    let asked = until_called(&client, &mut harness, "library add");
    assert!(asked.contains(&"library add --link -- /music".to_owned()), "{asked:?}");
    assert!(
        shows(&harness, "117 songs added. 2 in the library already.")
            && shows(&harness, "c.mp3: it is broken")
    );

    next(&mut harness, 1);
    picture(&harness, "setup-3");
    assert!(harness.find(Role::Button, "Copy winget install --id astral-sh.uv").is_some());
    assert!(harness.find(Role::Button, "Copy uv tool install yt-dlp").is_some());
    harness.click(Role::Button, "Copy sudo pacman -S ffmpeg");
    harness.settle();
    assert!(shows(&harness, "Copied the command"));
    assert!(harness.find(Role::Button, "How to install spotDL").is_some());
    let mut installed = state(0);
    installed["programs"] =
        json!([program("FFmpeg", true, &[]), program("yt-dlp", true, &[]), program("spotDL", true, &[])]);
    installed["programs"][1]["update"] = "uv tool upgrade yt-dlp".into();
    installed["programs"][2]["update"] = "".into();
    answer(&client, "setup", installed);
    wait(&mut harness, |gui| !gui.model.setup.now.loading);
    harness.click(Role::Button, "Check again");
    until(&mut harness, "All programs that Tarab uses are here.");
    until(&mut harness, "All programs are here");
    picture(&harness, "setup-3-found");
    assert!(harness.find(Role::Button, "How to update it: spotDL").is_some());
    assert!(harness.find(Role::Button, "Copy the command to update: FFmpeg").is_none());
    harness.click(Role::Button, "Copy the command to update: yt-dlp");
    harness.settle();
    assert!(shows(&harness, "Copied the command"));

    next(&mut harness, 1);
    picture(&harness, "setup-4");
    assert!(
        harness.find(Role::Heading, "Spotify").is_some() && harness.find(Role::Heading, "Last.fm").is_none()
    );
    next(&mut harness, 2);
    picture(&harness, "setup-5");
    assert!(shows(&harness, "Not possible here: no timers here"));
    wait(&mut harness, |gui| !gui.model.setup.now.loading);
    harness.click(Role::Switch, "Do count_plays?");
    until_called(&client, &mut harness, "setup --count-plays on");

    answer(&client, "setup", state(117));
    harness.app.model.setup.now.reload();
    next(&mut harness, 1);
    until(&mut harness, "117 songs in /music/new/Tracks");
    picture(&harness, "setup-6");
    assert!(shows(&harness, "On: Make a new playlist each day"), "as Settings calls it");
    calls(&client);
    harness.click(Role::Button, "Play something");
    assert_eq!(until_called(&client, &mut harness, "query"), ["query -- library | play --background"]);
}

#[test]
fn what_the_setup_refuses_is_said_and_the_page_stays() {
    let (client, mut harness) = start_empty(state(0));
    next(&mut harness, 1);
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "UsageError", "message": "It has other files", "exit_code": 2}});
    client.answers.lock().unwrap().insert(0, ("setup --folder".into(), refused));
    harness.click(Role::Button, "Choose another…");
    harness.app.shared.choose_there(vec!["/full".into()]);
    until_called(&client, &mut harness, "setup --folder=/full");
    assert!(shows(&harness, "/music/new"), "the page is still there");
}

#[test]
fn who_does_without_the_guide_is_not_asked_again() {
    let (_, mut harness) = start_empty(state(0));
    harness.click(Role::Button, "I will do it myself");
    harness.settle();
    assert_eq!(harness.app.page, Page::Home);
    assert!(harness.find(Role::Heading, "Add your music").is_some());
    assert!(harness.app.window.state.without_guide);
    harness.click(Role::Button, "Add songs from a folder");
    harness.settle();
    assert!(settings::is_open(&harness, "Library"), "the guide is over");
}

#[test]
fn a_missing_disk_is_no_empty_library() {
    let mut gone = state(0);
    gone["needed"] = false.into();
    gone["library"]["songs"] =
        place("/disk/Tracks", 0, "The folder of the songs is not there: /disk/Tracks.");
    let (client, mut harness) = start_empty(gone);
    assert_eq!(harness.app.page, Page::Home);
    picture(&harness, "missing");
    assert!(shows(&harness, "The folder of the songs is not there: /disk/Tracks."));
    harness.click(Role::Button, "Choose where it is…");
    harness.app.shared.choose_there(vec!["/elsewhere".into()]);
    until_called(&client, &mut harness, "library use -- /elsewhere");
    answer(&client, "setup", state(5));
    harness.click(Role::Button, "Try again");
    wait(&mut harness, |gui| {
        gui.model.setup.now.value.as_ref().is_some_and(|it| it.library.songs.items == 5)
    });
    assert!(!shows(&harness, "The folder of the songs is not there"));
}

/// Settings → Library, with a move that broke off or not.
fn library(unfinished: Value) -> (Arc<Fake>, Harness<Gui>) {
    library_with(json!({"songs": place("/music/Tracks", 1, ""),
        "playlists": place("/music/Playlists", 2, ""), "unfinished_move": unfinished}))
}

fn library_with(folders: Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    answer(&client, "library show", folders);
    harness.app.page = Page::Settings;
    harness.settle();
    settings::open_group(&mut harness, "Library");
    until(&mut harness, "/music/Tracks");
    harness.settle();
    calls(&client);
    (client, harness)
}

#[test]
fn a_move_tells_first_what_it_does() {
    let (client, mut harness) = library(Value::Null);
    picture(&harness, "library");
    assert!(shows(&harness, "1 song, 3.0 GB. 200.0 GB free."));
    let moved = json!({"songs": 1, "size": 3_u64 << 30, "linked": false, "left": ["/music/cover.jpg"],
                       "notes": ["Close the other player."]});
    answer(&client, "--dry-run library move", moved.clone());
    answer(&client, "library move", moved);
    harness.click(Role::Button, "Move…");
    harness.app.shared.choose_there(vec!["/big".into()]);
    until(&mut harness, "Every file is copied and compared.");
    harness.settle();
    assert_eq!(calls(&client), ["--dry-run library move -- /big"]);
    harness.click(Role::Button, "Move");
    let asked = until_called(&client, &mut harness, "library move");
    assert!(asked.contains(&"library move -- /big".to_owned()), "{asked:?}");
    assert!(shows(&harness, "Close the other player."));
}

#[test]
fn a_move_that_broke_off_goes_on_or_is_forgotten() {
    let (client, mut harness) = library(json!({"folder": "/big", "in_use": false}));
    picture(&harness, "unfinished");
    assert!(shows(&harness, "The library is still in its old place, and works."));
    harness.click(Role::Button, "Go on with the move");
    until_called(&client, &mut harness, "library move -- /big");
    harness.click(Role::Button, "Forget it");
    until_called(&client, &mut harness, "library move --give-up");
}

#[test]
fn the_setup_can_run_again() {
    let (client, mut harness) = library(Value::Null);
    answer(&client, "setup", state(5));
    harness.resize(1200, 1000);
    harness.settle();
    harness.click(Role::Button, "Run the setup again");
    wait(&mut harness, |gui| gui.page == Page::Setup);
    next(&mut harness, 1);
    until(&mut harness, "Your songs are in /music/new/Tracks");
    assert!(harness.find(Role::Button, "Use this folder").is_none(), "nobody loses a library here");
}

/// With the space, it is not `player status`.
const PLAY: &str = "play ";

/// What `play` says without mpv, and then the setup without it.
fn no_player(client: &Fake) {
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []}, "error": {"type": "UsageError",
        "message": "No player is installed.", "exit_code": 2, "action": "install_programs"}});
    client.answers.lock().unwrap().insert(0, (PLAY.into(), refused));
    let mut without = state(3);
    without["programs"][0] = program("mpv", false, &["sudo pacman -S mpv"]);
    answer(client, "setup", without);
}

/// To the terminal and back.
fn install_elsewhere(client: &Fake, harness: &mut Harness<Gui>) {
    harness.ctx.set_window_focused(false);
    harness.settle();
    client.answers.lock().unwrap().retain(|(start, _)| start != PLAY);
    answer(client, "setup", state(3));
    harness.ctx.set_window_focused(true);
    until(harness, "mpv: found");
    harness.settle();
}

#[test]
fn from_a_song_without_a_player_to_the_song_that_plays() {
    let (client, mut harness) = start();
    no_player(&client);
    calls(&client);
    harness.click(Role::Button, "Play");
    until(&mut harness, "No player is installed.");
    harness.settle();
    let [chosen] = &calls(&client)[..] else { panic!("one command") };
    harness.frame();
    harness.click(Role::Button, "Show the programs");
    until(&mut harness, "mpv: missing");
    harness.settle();
    picture(&harness, "no-player");
    assert!(harness.find(Role::Button, "Play what you chose").is_none(), "not yet");
    harness.click(Role::Button, "Check again");
    until(&mut harness, "Still missing: mpv, FFmpeg, yt-dlp, spotDL");

    install_elsewhere(&client, &mut harness);
    picture(&harness, "a-player");
    harness.click(Role::Button, "Play what you chose");
    assert_eq!(until_called(&client, &mut harness, "play"), std::slice::from_ref(chosen));
    assert_eq!(harness.app.page, Page::Tracks, "where the song was chosen");
    assert!(harness.app.model.setup.wanted.is_none());
}

/// From the message to the player and yt-dlp, which a preview also needs, and back to what was chosen.
fn install_for_a_preview(client: &Fake, harness: &mut Harness<Gui>) {
    harness.click(Role::Button, "Show the programs");
    until(harness, "mpv: missing");
    install_elsewhere(client, harness);
    assert!(harness.find(Role::Button, "Play what you chose").is_none(), "yt-dlp is still missing");
    let mut all = state(3);
    all["programs"][2] = program("yt-dlp", true, &[]);
    answer(client, "setup", all);
    harness.click(Role::Button, "Check again");
    until(harness, "yt-dlp: found");
    harness.settle();
    calls(client);
    harness.click(Role::Button, "Play what you chose");
}

/// A program that is missing says nothing about the song.
#[test]
fn from_a_preview_without_a_player_to_the_preview() {
    let (client, mut harness) = suggestions::discover();
    no_player(&client);
    harness.click(Role::Button, "Preview: New - First");
    until(&mut harness, "No player is installed.");
    harness.settle();
    assert!(!shows(&harness, "No preview of this song"));
    install_for_a_preview(&client, &mut harness);
    let asked = until_called(&client, &mut harness, "play");
    assert!(asked[0].starts_with("play --background --start=1 --url"), "{asked:?}");
    assert_eq!(harness.app.page, Page::Discover);
}

/// A result of a search is no suggestion.
#[test]
fn from_a_result_without_a_player_to_the_result() {
    let (client, mut harness) = suggestions::discover();
    no_player(&client);
    harness.app.shared.send(Box::new(|model, ui| {
        model.suggestions.listen(ui, &mut model.shared, "https://youtu.be/zzzzzzzzzzz", "Bahr");
    }));
    until(&mut harness, "No player is installed.");
    harness.settle();
    install_for_a_preview(&client, &mut harness);
    let asked = until_called(&client, &mut harness, "play");
    assert_eq!(asked, ["play --background --start=1 --url https://youtu.be/zzzzzzzzzzz"]);
}

#[test]
fn the_trash_is_emptied_only_after_a_question() {
    for (size, text) in [("normal", 1.0), ("large-text", 1.5)] {
        let (client, mut harness) = library_with_trash();
        harness.ctx.set_theme(crate::theme::light(Default::default()));
        harness.ctx.set_system_text_scale(text);
        harness.settle();
        assert!(shows(&harness, "12 songs, 1.0 GB. They went with a daily playlist, or were there twice."));
        picture(&harness, &format!("trash-{size}"));
        harness.click(Role::Button, "Empty the trash…");
        harness.settle();
        assert!(shows(&harness, "Delete 12 songs for good?"));
        picture(&harness, &format!("trash-question-{size}"));
        assert!(!calls(&client).iter().any(|line| line.contains("empty-trash")));
        harness.click(Role::Button, "Delete for good");
        until_called(&client, &mut harness, "library empty-trash");
    }
}

#[test]
fn without_anything_in_the_trash_there_is_no_button() {
    let (_, harness) = library(Value::Null);
    assert!(!shows(&harness, "Empty the trash…"));
}

#[test]
fn a_full_disk_leads_to_what_takes_the_space() {
    let (client, mut harness) = library_with_trash();
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "FullDiskError", "message": "The disk is full.", "exit_code": 1, "action": "full_disk"}});
    client.answers.lock().unwrap().push((String::new(), refused));
    harness.app.page = Page::Home;
    harness.app.model.library_changed();
    until(&mut harness, "Show what takes the space");
    client.answers.lock().unwrap().pop();
    harness.click(Role::Button, "Show what takes the space");
    until(&mut harness, "Empty the trash…");
}

fn library_with_trash() -> (Arc<Fake>, Harness<Gui>) {
    library_with(
        json!({"songs": place("/music/Tracks", 1, ""), "playlists": place("/music/Playlists", 2, ""),
        "trash": {"folder": "/state/trash", "songs": 12, "size": 1_u64 << 30, "same_disk": true},
        "unfinished_move": null}),
    )
}
