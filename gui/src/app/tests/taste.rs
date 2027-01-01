//! What the user likes: from the guide to music, without a song or a play.

use cpui::Appearance;

use super::features::{answer, until, until_called};
use super::setup::{next, start_empty, state};
use super::*;
use crate::colour::contrast;
use crate::theme::Tint;

/// What `tarab setup` says for a new library when the user likes these.
fn likes(genres: &[&str], artists: &[&str]) -> Value {
    let mut found = state(0);
    found["needed"] = false.into();
    found["taste"]["genres"] = genres.into();
    found["taste"]["artists"] = artists.into();
    found
}

fn is_pressed(harness: &Harness<Gui>, name: &str) -> bool {
    harness.get(Role::Button, name).node.toggled() == Some(cpui::accesskit::Toggled::True)
}

#[test]
fn a_new_user_comes_from_genres_and_artists_to_music() {
    let (client, mut harness) = start_empty(state(0));
    next(&mut harness, 5);
    assert!(shows(&harness, "What do you like?"));
    assert!(shows(&harness, "It stays on this computer until you ask for recommendations."));
    calls(&client);

    answer(&client, "setup --genres", likes(&["Jazz"], &[]));
    harness.click(Role::Button, "Jazz");
    harness.settle();
    assert!(is_pressed(&harness, "Jazz"), "at once");
    until_called(&client, &mut harness, "setup --genres=Jazz --artists");

    let mut looked = likes(&["Jazz"], &[]);
    looked["found_artists"] = json!(["Mira Vale", "Mira"]);
    answer(&client, "setup --find-artist", looked);
    harness.click(Role::TextInput, "Name of an artist");
    harness.type_text("mira");
    harness.settle();
    assert!(calls(&client).is_empty(), "nothing is asked while somebody types");
    harness.click(Role::Button, "Look on YouTube Music");
    until_called(&client, &mut harness, "setup --find-artist=mira");
    until(&mut harness, "Mira Vale");
    answer(&client, "setup --genres", likes(&["Jazz"], &["Mira Vale"]));
    harness.click(Role::Button, "Mira Vale");
    until_called(&client, &mut harness, "setup --genres=Jazz --artists=Mira Vale");
    wait(&mut harness, |gui| gui.model.home.page.value.is_some());
    picture(&harness, "taste");

    next(&mut harness, 1);
    harness.click(Role::Button, "Previous step");
    harness.settle();
    assert!(is_pressed(&harness, "Jazz") && is_pressed(&harness, "Mira Vale"), "the answers are still there");

    next(&mut harness, 2);
    assert!(shows(&harness, "New songs go to /music/new/Tracks"));
    assert!(harness.find(Role::Button, "Play something").is_none(), "there is nothing to play");
    picture(&harness, "taste-done");
    calls(&client);
    let song = json!({"artist": "New", "title": "Song", "url": "https://music.youtube.com/watch?v=1", "seed": "Jazz"});
    answer(&client, "recommend --size=15 --from-history", json!({"recommendations": [song]}));
    harness.click(Role::Button, "Find songs that I like");
    until_called(&client, &mut harness, "recommend --size=15 --from-history");
    assert_eq!(harness.app.page, Page::Discover);
    until(&mut harness, "1 song");
}

/// A name that is typed is added with Enter, and a click takes it out again.
#[test]
fn an_artist_is_typed_and_taken_back() {
    let (client, mut harness) = start_empty(likes(&[], &[]));
    harness.app.model.setup.step = super::setup::TASTE;
    harness.app.page = Page::Setup;
    harness.settle();
    calls(&client);
    answer(&client, "setup --genres", likes(&[], &["-M-"]));
    harness.click(Role::TextInput, "Name of an artist");
    harness.type_text(" -M- ");
    harness.key(cpui::Key::Enter);
    until_called(&client, &mut harness, "setup --genres --artists=-M-");
    answer(&client, "setup --genres", likes(&[], &[]));
    harness.click(Role::Button, "-M-");
    assert_eq!(
        until_called(&client, &mut harness, "setup --genres --artists").last().unwrap(),
        "setup --genres --artists"
    );
    wait(&mut harness, |gui| gui.setup.now.value.as_ref().is_some_and(|it| it.taste.is_empty()));
    assert!(harness.find(Role::Button, "-M-").is_none());
}

/// Typing only adds, also in another spelling: a click takes away.
#[test]
fn a_name_that_is_typed_twice_stays() {
    let (client, mut harness) = start_empty(likes(&[], &["Mira Vale"]));
    harness.app.model.setup.step = super::setup::TASTE;
    harness.app.page = Page::Setup;
    harness.app.model.setup.now.value.as_mut().unwrap().taste.known_artists = vec!["Juno Reed".into()];
    harness.settle();
    calls(&client);
    answer(&client, "setup --genres", likes(&[], &["Mira Vale", "Juno Reed"]));
    for name in ["Mira Vale", "mira vale", "juno reed"] {
        harness.click(Role::TextInput, "Name of an artist");
        harness.type_text(name);
        harness.key(cpui::Key::Enter);
        harness.settle();
        assert!(is_pressed(&harness, "Mira Vale"), "{name}");
    }
    let asked = until_called(&client, &mut harness, "setup --genres --artists=Mira Vale --artists=Juno Reed");
    assert!(asked.iter().all(|line| line.contains("--artists=Mira Vale")), "{asked:?}");
    assert!(is_pressed(&harness, "Juno Reed"));
}

/// The server answers the first click after the second: what is shown and saved in the end is the second.
#[test]
fn quick_clicks_all_count() {
    let (client, mut harness) = start_empty(likes(&[], &[]));
    harness.app.model.setup.step = super::setup::TASTE;
    harness.app.page = Page::Setup;
    harness.settle();
    calls(&client);
    answer(&client, "setup --genres=Jazz --genres=Pop", likes(&["Jazz", "Pop"], &[]));
    answer(&client, "setup --genres=Jazz --artists", likes(&["Jazz"], &[]));
    *client.held.lock().unwrap() = Some("setup --genres=Jazz --artists".into());
    harness.click(Role::Button, "Jazz");
    harness.click(Role::Button, "Pop");
    harness.settle();
    assert!(is_pressed(&harness, "Jazz") && is_pressed(&harness, "Pop"));
    *client.held.lock().unwrap() = None;
    until_called(&client, &mut harness, "setup --genres=Jazz --genres=Pop --artists");
    wait(&mut harness, |gui| gui.setup.now.value.as_ref().is_some_and(|it| it.taste.genres.len() == 2));
    assert!(is_pressed(&harness, "Jazz") && is_pressed(&harness, "Pop"));
}

/// A new library with nothing chosen: the first recommendations are no error, and lead to the page.
#[test]
fn without_anything_the_page_is_offered_and_nothing_is_red() {
    let (client, mut harness) = start_empty(likes(&[], &[]));
    let nothing = "There is nothing to start from yet. Say what you like, or play some music.";
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "NothingYetError", "message": nothing, "exit_code": 1, "action": "choose_taste"}});
    client.answers.lock().unwrap().insert(0, ("recommend --size".into(), refused));
    harness.app.page = Page::Discover;
    harness.settle();
    harness.click(Role::Button, "Find more");
    until(&mut harness, nothing);
    harness.settle();
    picture(&harness, "taste-nothing");
    assert!(harness.find(Role::Alert, nothing).is_none());
    harness.click(Role::Button, "Choose what you like");
    draw_until(&mut harness, "what the user likes", |harness| {
        super::settings::is_open(harness, "Recommendations")
    });
}

/// Home has something for somebody who only said what they like, and still the ways to music of their own.
#[test]
fn home_goes_without_songs() {
    let (client, mut harness) = start_empty(likes(&["Jazz"], &[]));
    let section = json!({"id": "recommended", "title": "Recommended songs", "kind": "recommendations",
        "reason": "", "made": null, "asks": true, "items": []});
    answer(
        &client,
        "home",
        json!({"greeting": "Good evening", "songs": 0, "plays": 0, "sections": [section]}),
    );
    harness.app.model.home.reload();
    until(&mut harness, "Recommended songs");
    harness.settle();
    picture(&harness, "taste-home");
    assert!(harness.find(Role::Button, "Allow recommended songs").is_some());
    assert!(harness.find(Role::Button, "Add songs from a folder").is_some());
}

#[test]
fn what_is_chosen_stands_out_and_moves_nothing() {
    for appearance in [Appearance::Light, Appearance::Dark] {
        let (client, mut harness) = start_empty(state(0));
        let tint = Tint::default();
        harness.ctx.set_themes(crate::theme::light(tint), crate::theme::dark(tint));
        harness.ctx.set_appearance(appearance);
        next(&mut harness, 5);
        let before = harness.get(Role::Button, "Jazz").rect();
        answer(&client, "setup --genres", likes(&["Jazz"], &[]));
        harness.click(Role::Button, "Jazz");
        until_called(&client, &mut harness, "setup --genres=Jazz");
        harness.advance(Duration::from_secs(1));
        assert!(is_pressed(&harness, "Jazz") && !is_pressed(&harness, "Pop"));
        assert_eq!(harness.get(Role::Button, "Jazz").rect(), before);
        let fill = |name| {
            let (chip, picture) = (harness.get(Role::Button, name).rect(), harness.snapshot());
            let row = (chip.y + chip.h / 2.0) as usize * picture.width as usize;
            cpui::Color::hex(picture.pixels[row + chip.x as usize + 5] & 0xff_ffff)
        };
        assert!(contrast(fill("Jazz"), fill("Pop")) >= 3.0);
    }
}

/// The library says what to do as long as it is empty.
#[test]
fn an_empty_library_leads_to_the_songs_of_a_folder() {
    let (client, mut harness) = start_empty(likes(&[], &[]));
    answer(&client, "list", json!([]));
    harness.click(Role::Link, "Library");
    until(&mut harness, "No songs yet");
    harness.settle();
    picture(&harness, "library-empty");
    harness.click(Role::Button, "Add songs from a folder");
    draw_until(&mut harness, "where songs are added", |harness| super::settings::is_open(harness, "Library"));
}

/// Each name can be clicked and “Next” is in the window, however large the text and small the window.
#[test]
fn the_page_fits_in_every_window() {
    let mut found = likes(&["Jazz", "Electronic"], &["The Paper Kites Club and Friends of the Orchestra"]);
    let genres = ["Pop", "Rock", "Hip-Hop", "Electronic", "Indie", "Jazz", "Classical", "Metal", "Afrobeats"];
    found["taste"]["known_genres"] = [genres, genres.map(|_| "Drum and Bass")].concat().into();
    found["taste"]["known_artists"] = ["Mira Vale", "Juno Reed", "Amber Field", "فيروز"].into();
    let themes = [("light", crate::theme::light as fn(_) -> _), ("dark", crate::theme::dark)];
    for (name, theme) in themes {
        for (size, (w, h), text) in [("small", (900, 480), 1.0), ("large-text", (1200, 760), 1.5)] {
            let (_, mut harness) = start_empty(found.clone());
            harness.ctx.set_theme(theme(Default::default()));
            harness.ctx.set_system_text_scale(text);
            harness.resize(w, h);
            for step in [super::setup::TASTE, crate::screens::setup::LAST] {
                harness.app.model.setup.step = step;
                harness.app.page = Page::Setup;
                harness.settle();
                picture(&harness, &format!("taste-{step}-{name}-{size}"));
                for button in harness.all(Role::Button) {
                    let place = button.rect();
                    assert!(place.x + place.w <= w as f32, "{size}: {:?} {place:?}", button.name());
                }
                let back = harness.get(Role::Button, "Previous step").rect();
                assert!(back.y + back.h <= h as f32, "{size}: {back:?}");
            }
        }
    }
}
