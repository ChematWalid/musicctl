//! What shows which list plays.

use cpui::Key;

use super::features::until_called;
use super::player::report;
use super::*;
use crate::nav::Page;
use crate::theme::space;

fn from(kind: &str, name: &str) -> Value {
    json!({"source": {"kind": kind, "name": name}})
}

fn about(harness: &Harness<Gui>, role: Role, name: &str) -> Option<String> {
    harness.get(role, name).node.description().map(|text| text.to_owned())
}

/// How the pixels around the cover of `row` differ from those around the one of `other`.
fn glows(harness: &Harness<Gui>, row: &str, other: &str) -> bool {
    let shot = harness.snapshot();
    let right_of_cover = |name: &str| {
        let row = harness.get(Role::Link, name).rect();
        let (x, y) = (row.x + space::TIGHT + size::COVER_SIDEBAR + 3.0, row.y + row.h / 2.0);
        shot.pixels[y as usize * shot.width as usize + x as usize]
    };
    right_of_cover(row) != right_of_cover(other)
}

#[test]
fn the_playlist_that_plays_is_marked_in_the_sidebar() {
    let (client, mut harness) = start();
    harness.click(Role::Link, "Library");
    wait(&mut harness, idle);
    assert!(!glows(&harness, "Mix", "Other"));
    report(&client, &mut harness, from("playlist", "Mix"));
    assert_eq!(about(&harness, Role::Link, "Mix").as_deref(), Some("Playing"));
    assert_eq!(about(&harness, Role::Link, "Other"), None);
    assert!(glows(&harness, "Mix", "Other"));

    let mut paused = from("playlist", "Mix");
    paused["state"] = "paused".into();
    report(&client, &mut harness, paused);
    assert_eq!(about(&harness, Role::Link, "Mix").as_deref(), Some("Paused"));
    assert!(glows(&harness, "Mix", "Other"), "a still glow");

    harness.click(Role::Link, "Mix");
    wait(&mut harness, idle);
    assert_eq!(about(&harness, Role::Link, "Mix").as_deref(), Some("Open now, Paused"));
}

#[test]
fn nothing_is_marked_for_a_preview_and_for_music_of_others() {
    let (client, mut harness) = start();
    let others = [json!({"source": null}), json!({"source": null, "preview": true}), from("library", "")];
    for more in others {
        report(&client, &mut harness, more);
        assert_eq!(about(&harness, Role::Link, "Mix").as_deref(), Some("Open now"));
        assert_eq!(about(&harness, Role::Link, "Other"), None);
        assert!(harness.find(Role::Button, "Play").is_some(), "the header starts Mix");
    }
}

#[test]
fn the_header_of_what_plays_pauses_it() {
    let (client, mut harness) = start();
    report(&client, &mut harness, from("playlist", "Mix"));
    assert!(harness.find(Role::Button, "Play").is_none());
    let top = |harness: &Harness<Gui>, name: &str| {
        let all = harness.all(Role::Button).into_iter().filter(|it| it.name() == Some(name));
        all.map(|it| it.center()).min_by(|a, b| a.1.total_cmp(&b.1)).unwrap()
    };
    calls(&client);
    harness.click_at(top(&harness, "Pause"));
    let called = until_called(&client, &mut harness, "player");
    assert!(!called.iter().any(|call| call.starts_with("play ")), "not from the start: {called:?}");

    let mut paused = from("playlist", "Mix");
    paused["state"] = "paused".into();
    report(&client, &mut harness, paused);
    let resume = harness.all(Role::Button).into_iter().filter(|it| it.name() == Some("Resume")).count();
    assert_eq!(resume, 2, "in the header and in the player bar");
    report(&client, &mut harness, from("playlist", "Other"));
    assert!(harness.find(Role::Button, "Play").is_some(), "another one with the same songs");
}

#[test]
fn the_player_bar_opens_the_list_that_plays() {
    let (client, mut harness) = start();
    report(&client, &mut harness, from("playlist", "Other"));
    harness.click(Role::Link, "Open Other");
    wait(&mut harness, |gui| gui.browse.source == Source::Playlist("Other".into()));
    assert_eq!(harness.app.page, Page::Tracks);
    report(&client, &mut harness, from("playlist", "Deleted"));
    assert!(harness.find(Role::Link, "Open Deleted").is_none());
    assert_eq!(harness.app.player.now.title.as_deref(), Some("Two"), "the music goes on");
}

#[test]
fn a_press_on_the_song_in_the_player_bar_opens_now_playing() {
    let (client, mut harness) = start();
    report(&client, &mut harness, from("playlist", "Mix"));
    harness.click(Role::Button, "Now playing");
    wait(&mut harness, |gui| gui.page == Page::Playing);
}

#[test]
fn a_card_with_the_keyboard_has_a_ring_and_one_under_the_pointer_has_none() {
    let (_, mut harness) = all_playlists::open(&all_playlists::many(20));
    harness.click(Role::Button, "List 000");
    harness.settle();
    let edge = |harness: &Harness<Gui>, name: &str| {
        let (shot, card) = (harness.snapshot(), harness.get(Role::Button, name).rect());
        let (x, y) = (card.x + card.w / 2.0, card.y - 2.0);
        shot.pixels[y as usize * shot.width as usize + x as usize]
    };
    let plain = edge(&harness, "List 001");
    let there = harness.get(Role::Button, "List 001").center();
    harness.move_to(there);
    harness.settle();
    assert_eq!(edge(&harness, "List 001"), plain, "only hovered");
    harness.key(Key::Right);
    harness.settle();
    assert_ne!(edge(&harness, "List 001"), plain);
}

#[test]
fn the_glow_breathes_only_while_music_plays_and_motion_is_wanted() {
    for (motion, state, breathes) in
        [(true, "playing", true), (false, "playing", false), (true, "paused", false)]
    {
        let (client, mut harness) = start_with(Setup::new().motion(motion));
        let mut more = from("playlist", "Mix");
        more["state"] = state.into();
        more["file"] = "One.mp3".into(); // the colour of its cover changes the themes
        report(&client, &mut harness, more);
        // Not `wait`: what breathes never settles.
        for _ in 0..500 {
            harness.frame();
            if !harness.app.shared.covers.is_loading() {
                break;
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        assert!(!harness.app.shared.covers.is_loading());
        for _ in 0..50 {
            harness.advance(Duration::from_millis(50)); // the colours change over some time
        }
        let mut seen = std::collections::BTreeSet::new();
        for _ in 0..12 {
            harness.advance(Duration::from_millis(200));
            let (shot, row) = (harness.snapshot(), harness.get(Role::Link, "Mix").rect());
            let (x, y) = (row.x + space::TIGHT + size::COVER_SIDEBAR + 3.0, row.y + row.h / 2.0);
            seen.insert(shot.pixels[y as usize * shot.width as usize + x as usize]);
        }
        assert_eq!(seen.len() > 2, breathes, "motion {motion}, {state}: {seen:?}");
    }
}
