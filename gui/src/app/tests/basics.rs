//! Filtering, playing from a list, and what the window keeps, through the window.

use cpui::Window as WindowId;

use super::features::{answer, until, until_called};
use super::*;
use crate::state::window::WhenClosed;

const FROM_TWO: &str = "play --background --start 2 --song=Two.mp3 -- Mix";

/// "Mix" with a filter that only "Two" passes.
fn start_filtered() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    let two = json!([{"index": 2, "label": "A - Two", "artist": "A", "title": "Two", "file": "Two.mp3"}]);
    answer(&client, "list --where=genre:jazz ", two);
    filter_by(&mut harness, "genre:jazz");
    wait(&mut harness, |gui| idle(gui) && gui.browse.applied_filter == "genre:jazz");
    (client, harness)
}

/// Waits for the line that plays something.
fn played(client: &Fake, harness: &mut Harness<Gui>) -> String {
    let plays = |line: &String| line.starts_with("play ") || line.contains("| play");
    let mut played = None;
    draw_until(harness, "a command that plays", |_| {
        played = calls(client).into_iter().find(plays);
        played.is_some()
    });
    harness.settle();
    played.unwrap()
}

fn ctrl_click(harness: &mut Harness<Gui>, row: usize) {
    let rows = harness.all(Role::Row);
    harness.hold_command(true);
    harness.click_at(rows[row].center());
    harness.hold_command(false);
    harness.settle();
}

#[test]
fn a_filter_ends_with_the_list_it_was_typed_for() {
    let (_, mut harness) = start_filtered();
    assert_eq!(harness.app.browse.shown().len(), 1);
    harness.click(Role::Link, "Library");
    wait(&mut harness, |gui| idle(gui) && gui.browse.source == Source::Library);
    let browse = &harness.app.browse;
    assert_eq!(browse.shown().len(), 3);
    assert_eq!((browse.filter.count(), browse.applied_filter.as_str()), (0, ""));
}

/// Something changes elsewhere.
#[test]
fn an_active_filter_is_named_and_cleared_with_one_click() {
    let (client, mut harness) = start_filtered();
    assert!(shows(&harness, "Showing 1 of 3 songs · genre:jazz"));
    assert!(shows(&harness, "3 songs, 3 min"), "the header is about the whole list");
    client.say(json!({"type": "library"}));
    wait(&mut harness, |gui| gui.shared.stale || gui.browse.tracks.loading);
    wait(&mut harness, idle);
    assert_eq!(harness.app.browse.shown().len(), 1, "read again with its filter");

    answer(&client, "list --where=genre:jazz ", json!([]));
    client.say(json!({"type": "library"}));
    until(&mut harness, "None of the 3 songs match genre:jazz");
    harness.click(Role::Button, "Clear the filter");
    wait(&mut harness, |gui| idle(gui) && gui.browse.shown().len() == 3);
    assert_eq!(harness.app.browse.filter.count(), 0);
    assert!(harness.find(Role::Button, "Clear the filter").is_none());
}

#[test]
fn a_mistake_in_the_filter_keeps_the_list() {
    let (client, mut harness) = start_filtered();
    let error = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "UsageError", "message": "Unknown field: gnre", "exit_code": 2}});
    client.answers.lock().unwrap().insert(0, ("list --where=gnre".into(), error));
    filter_by(&mut harness, "gnre:rap");
    until(&mut harness, "Unknown field: gnre");
    assert!(shows(&harness, "Showing 1 of 3 songs · genre:jazz"), "the old filter is still on");
    harness.click(Role::Link, "Library");
    wait(&mut harness, |gui| idle(gui) && gui.browse.source == Source::Library);
    assert!(!shows(&harness, "Unknown field: gnre"));
}

/// This song is there twice: it is the second one.
#[test]
fn one_chosen_song_plays_on_through_the_list() {
    let (client, mut harness) = start();
    choose(&mut harness, 1, "Play");
    assert_eq!(played(&client, &mut harness), FROM_TWO);

    let rows = harness.all(Role::Row);
    harness.click_at(rows[1].center());
    harness.key(cpui::Key::Enter);
    assert_eq!(played(&client, &mut harness), FROM_TWO, "Enter does the same");

    choose(&mut harness, 2, "Play");
    assert_eq!(played(&client, &mut harness), "play --background --start 3 --song=One.mp3 -- Mix");
    choose(&mut harness, 1, "Play only this");
    let line = played(&client, &mut harness);
    assert!(line.contains("Two") && line.ends_with("| play --background"), "{line}");
}

/// The list with names has only songs whose file is there.
#[test]
fn a_song_whose_file_is_gone_counts_but_does_not_play() {
    let (client, mut harness) = start();
    let rows = [(2, "Two"), (3, "One")].map(|(index, title)| {
        json!({"index": index, "label": title, "artist": "A", "title": title, "file": format!("{title}.mp3")})
    });
    answer(&client, "list --where=  -- Mix", json!(rows));
    let gone = json!({"index": 1, "label": "Gone", "file": "Gone.mp3", "duration": 60});
    answer(&client, "list -- Mix", json!([gone, rows[0], rows[1]]));
    client.say(json!({"type": "library"}));
    wait(&mut harness, |gui| idle(gui) && gui.browse.shown().first().is_some_and(|track| track.missing));
    choose(&mut harness, 1, "Play");
    assert_eq!(played(&client, &mut harness), FROM_TWO);
    let row = harness.all(Role::Row)[0].center();
    harness.click_at(row);
    harness.key(cpui::Key::Enter);
    until(&mut harness, "The file of “Gone” is gone");
    assert!(calls(&client).is_empty());
}

#[test]
fn the_statistics_are_read_again_after_a_song_when_they_are_shown() {
    let (client, mut harness) = start();
    harness.click(Role::Link, "Statistics");
    until_called(&client, &mut harness, "stats");
    harness.click(Role::Link, "Library");
    wait(&mut harness, idle);
    calls(&client);
    play(&client, &mut harness, "Song.mp3", 1.0);
    assert!(calls(&client).is_empty(), "not at once");
    harness.click(Role::Link, "Statistics");
    until_called(&client, &mut harness, "stats");
}

#[test]
fn a_filtered_list_is_played_as_it_is_shown() {
    let (client, mut harness) = start_filtered();
    choose(&mut harness, 0, "Play");
    let line = played(&client, &mut harness);
    assert!(line.contains("where file~") && line.ends_with("--start 1 --song \"Two.mp3\""), "{line}");
}

#[test]
fn several_chosen_songs_have_a_bar_and_play_alone() {
    let (client, mut harness) = start();
    let rows = harness.all(Role::Row);
    harness.click_at(rows[0].center());
    harness.settle();
    assert!(!shows(&harness, "selected"), "a click only shows the details");
    ctrl_click(&mut harness, 1);
    assert!(shows(&harness, "2 songs selected"));
    assert_eq!(harness.all(Role::Row)[0].rect().y, rows[0].rect().y, "no row moves");
    harness.app.tracks.pane = true;
    harness.resize(900, 480);
    harness.settle();
    let edge = 900.0 - size::DETAILS_NARROW;
    for name in ["Play 2 songs", "Add to…", "Remove", "Clear the selection"] {
        assert!(harness.get(Role::Button, name).rect().right() <= edge, "{name} is cut off");
    }
    harness.resize(1200, 760);
    harness.settle();
    harness.click(Role::Button, "Play 2 songs");
    let line = played(&client, &mut harness);
    assert!(line.contains("One") && line.contains("Two") && !line.contains("--start"), "{line}");

    harness.click(Role::Button, "Play");
    assert_eq!(played(&client, &mut harness), "play --background -- Mix");
    ctrl_click(&mut harness, 1);
    assert!(shows(&harness, "1 song selected"));
    harness.click(Role::Button, "Clear the selection");
    harness.settle();
    assert!(harness.app.browse.selection.is_empty() && !shows(&harness, "selected"));
}

/// The song that musicctl would go on with.
fn last_song() -> Value {
    json!({"player": null, "state": "stopped", "artist": "A", "title": "Last", "file": "Last.mp3",
           "position": 42.0, "duration": 200.0})
}

/// The answer says what the event says too: the order of the two does not matter. The second press comes
/// while it starts, or pauses it.
#[test]
fn the_last_song_waits_in_the_player_bar() {
    let (client, mut harness) = start();
    assert!(shows(&harness, "Nothing is playing"));
    answer(&client, "player last", last_song());
    answer(&client, "play --resume", json!({"player": "mpv"}));
    client.say(json!({"type": "player", "player": null, "state": "stopped"}));
    until(&mut harness, "0:42");
    assert!(shows(&harness, "Last") && !shows(&harness, "Nothing is playing"));
    let off = |name| harness.get(Role::Button, name).node.is_disabled();
    assert!(off("Previous") && off("Next") && off("Mute"));
    harness.advance(Duration::from_secs(5));
    assert!(shows(&harness, "0:42"), "it does not play");
    assert!(calls(&client).is_empty(), "nothing plays by itself");

    let now =
        json!({"player": "mpv", "state": "playing", "title": "Last", "file": "Last.mp3", "position": 43.0});
    answer(&client, "player status", now);
    harness.click(Role::Button, "Resume");
    harness.shortcut(cpui::Shortcut::command('p'));
    let mut lines = until_called(&client, &mut harness, "own");
    lines.retain(|line| line != "player pause");
    assert_eq!(lines, ["play --resume --background", "own mpv"], "once");
    wait(&mut harness, |gui| !gui.shared.controls.is_waiting());

    play(&client, &mut harness, "Last.mp3", 43.0);
    harness.click(Role::Button, "Pause");
    assert_eq!(until_called(&client, &mut harness, "player"), ["player pause"]);
}

/// A window that plays music of its own.
fn start_playing() -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = start();
    play(&client, &mut harness, "Song.mp3", 1.0);
    client.own_player(Some("mpv"));
    calls(&client);
    (client, harness)
}

/// Asks the window to close, as its title bar does.
fn close(harness: &mut Harness<Gui>) -> bool {
    let closes = harness.app.close_requested(WindowId::MAIN);
    harness.settle();
    closes
}

#[test]
fn closing_asks_about_the_music_until_the_answer_is_remembered() {
    let (client, mut harness) = start_playing();
    assert!(!close(&mut harness));
    harness.click(Role::Button, "Cancel");
    harness.settle();
    assert!(harness.find(Role::Button, "Keep playing").is_none());

    assert!(!close(&mut harness));
    assert!(harness.click(Role::Button, "Stop the music").close_window);
    assert!(calls(&client).is_empty(), "the player still ends with the window");
    let state = &harness.app.window.state;
    assert_eq!((state.when_closed, &state.left_playing), (None, &None));

    harness.settle();
    assert!(!close(&mut harness));
    harness.click(Role::CheckBox, "Remember");
    assert!(harness.click(Role::Button, "Keep playing").close_window);
    assert_eq!(calls(&client), ["own nothing"]);
    let state = &harness.app.window.state;
    assert_eq!((state.when_closed, state.left_playing.as_deref()), (Some(WhenClosed::Keep), Some("mpv")));
    client.own_player(Some("mpv"));
    assert!(close(&mut harness), "it does not ask again");
}

#[test]
fn closing_asks_only_about_music_of_this_window_that_plays() {
    let (client, mut harness) = start();
    assert!(close(&mut harness));
    play(&client, &mut harness, "Song.mp3", 1.0);
    assert!(close(&mut harness), "another program plays");
    client.own_player(Some("mpv"));
    harness.app.window.state.when_closed = Some(WhenClosed::Keep);
    harness.app.player.now.state = crate::state::client::State::Paused;
    calls(&client);
    assert!(close(&mut harness));
    assert!(calls(&client).is_empty(), "a paused player ends with the window");
}

#[test]
fn the_choice_for_closing_is_a_setting() {
    let (_, mut harness) = start();
    harness.click(Role::Link, "Settings");
    super::settings::open_group(&mut harness, "Playback");
    harness.click(Role::ComboBox, "When the GUI closes");
    harness.click(Role::ListBoxOption, "Keep playing");
    harness.settle();
    assert_eq!(harness.app.window.state.when_closed, Some(WhenClosed::Keep));
}

/// A window that finds `state` in its file.
pub fn restart(name: &str, state: &Value) -> (std::path::PathBuf, Arc<Fake>, Harness<Gui>) {
    let folder = std::env::temp_dir().join(format!("musicctl-gui-restart-{}-{name}", std::process::id()));
    std::fs::create_dir_all(&folder).unwrap();
    let path = folder.join("window.json");
    std::fs::write(&path, state.to_string()).unwrap();
    let client = Arc::new(Fake::default());
    let window = Window::load(Some(path.clone()));
    let mut harness = Harness::new(Gui::new(client.clone(), window));
    harness.resize(1200, 760);
    wait(&mut harness, idle);
    (path, client, harness)
}

#[test]
fn a_window_opens_where_the_last_one_was() {
    let state = json!({"page": "query", "source": {"playlist": "Mix"}, "details": true});
    let (path, client, mut harness) = restart("same", &state);
    assert_eq!(harness.app.page, Page::Query);
    assert_eq!(harness.app.browse.source, Source::Playlist("Mix".into()));
    assert_eq!(harness.app.browse.shown().len(), 3);
    assert!(calls(&client).is_empty(), "nothing plays by itself");

    harness.click(Role::Link, "Statistics");
    harness.frame();
    let saved = || std::fs::read_to_string(&path).unwrap();
    assert!(!saved().contains("stats"), "not at once");
    harness.advance(Duration::from_millis(1100));
    harness.frame();
    let kept = Window::load(Some(path.clone())).state;
    assert_eq!((kept.page, kept.size, kept.details), (Page::Stats, (1200.0, 760.0), true));
    std::fs::remove_dir_all(path.parent().unwrap()).unwrap();
}

#[test]
fn a_playlist_that_is_gone_opens_the_library() {
    let (path, _, mut harness) =
        restart("gone", &json!({"page": "tracks", "source": {"playlist": "Deleted"}}));
    wait(&mut harness, |gui| idle(gui) && gui.browse.source == Source::Library);
    std::fs::remove_dir_all(path.parent().unwrap()).unwrap();
}

#[test]
fn music_that_was_left_playing_is_taken_over() {
    let folder = std::env::temp_dir().join(format!("musicctl-gui-left-{}", std::process::id()));
    let mut window = Window::load(Some(folder.join("window.json")));
    window.state.left_playing = Some("mpv".into());
    let client = Arc::new(Fake::default());
    answer(&client, "player status", json!({"player": "mpv", "state": "playing", "title": "Song"}));
    let mut harness = Harness::new(Gui::new(client.clone(), window));
    wait(&mut harness, |gui| gui.player.now.player.is_some());
    assert_eq!(client.owned_player().as_deref(), Some("mpv"));
}

#[test]
fn a_song_of_a_query_plays_on_through_its_result() {
    let (client, mut harness) =
        super::features::start_query("library | sort title", &[("library", "source"), ("sort", "transform")]);
    let rows = harness.all(Role::Row);
    harness.click_at(rows[1].center());
    harness.key(cpui::Key::Enter);
    assert_eq!(played(&client, &mut harness), "query -- library | sort title | play --background --start 2");
}

/// The picture is read in the frame between.
#[test]
fn a_playlist_in_the_sidebar_opens_by_its_cover_too() {
    let (client, mut harness) = start();
    answer(&client, "list", json!([{"name": "Mix", "tracks": 3, "front": ["One.mp3"]}]));
    answer(&client, "list --where", json!([]));
    answer(&client, "list -- ", json!([]));
    harness.app.browse.source = Source::Library;
    harness.app.shared.stale = true;
    wait(&mut harness, |gui| idle(gui) && gui.shared.known_playlists().len() == 1);
    for _ in 0..50 {
        harness.frame();
        std::thread::sleep(Duration::from_millis(5));
    }
    let row = harness.get(Role::Link, "Mix").rect();
    harness.click_at((row.x + size::COVER_SIDEBAR / 2.0, row.y + row.h / 2.0));
    wait(&mut harness, |gui| gui.browse.source == Source::Playlist("Mix".into()));
}

#[test]
fn a_lost_connection_is_said_once() {
    let (_, mut harness) = start();
    harness.app.shared.offline = Some("It does not answer".into());
    harness.settle();
    let alerts = harness.all(Role::Alert);
    assert_eq!(alerts.iter().filter(|it| it.name() == Some("No connection to musicctl")).count(), 1);
}

/// `sides` are the pixels of its colour at the sides of the first and the last row.
#[test]
fn the_ring_around_the_songs_is_whole_and_only_for_the_keyboard() {
    let (_, mut harness) = start();
    let ring = harness.ctx.theme().accent;
    let sides = |harness: &Harness<Gui>| {
        let shot = harness.snapshot();
        let scale = shot.width as f32 / 1200.0;
        let row = harness.all(Role::Row)[1].rect();
        let y = ((row.y + row.h / 2.0) * scale) as usize;
        let near = |pixel: u32| {
            let part = |shift: u32| (pixel >> shift & 255) as f32 / 255.0;
            (part(16) - ring.r).abs() + (part(8) - ring.g).abs() + (part(0) - ring.b).abs() < 0.1
        };
        let line = &shot.pixels[y * shot.width as usize..][..shot.width as usize];
        let has = |x: f32| {
            let at = (x * scale) as usize;
            line[at.saturating_sub(5)..at + 5].iter().any(|&pixel| near(pixel))
        };
        (has(row.x), has(row.x + row.w))
    };
    harness.click_at(harness.all(Role::Row)[1].center());
    harness.settle();
    assert_eq!(sides(&harness), (false, false), "the mouse needs none");
    harness.key(cpui::Key::Down);
    harness.settle();
    assert_eq!(sides(&harness), (true, true));
}
