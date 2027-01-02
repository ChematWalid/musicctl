//! The picture of a playlist: the one that the user chose, else the covers of its songs, and the same everywhere.

use cpui::Rect;

use super::all_playlists::{are_there, open};
use super::features::{answer, start_smart, until, until_called};
use super::gallery::look_in_sizes;
use super::home;
use super::*;
use crate::args;
use crate::state::asked::PlaylistsAction;
use crate::state::overview::View;
use crate::theme::space;

/// One pixel in this colour, which nothing else has.
const OWN: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/src/app/tests/own_cover.png");
const OWN_COLOUR: u32 = 0x00ff_00ff;
const SIDEBAR_ENDS: f32 = size::SIDEBAR;

fn mix(cover: Value) -> Value {
    json!({"name": "Mix", "tracks": 3, "front": ["One.mp3"], "cover": cover})
}

/// The songs of "Mix", which has this `cover`.
fn start_with_cover(cover: Value) -> (Arc<Fake>, Harness<Gui>) {
    let (client, mut harness) = open(&json!([mix(cover)]));
    let songs = [(1, "One"), (2, "Two")].map(|(index, title)| {
        json!({"index": index, "label": title, "artist": "A", "title": title, "file": format!("{title}.mp3"),
               "duration": 60})
    });
    answer(&client, "list -- ", json!(songs));
    answer(&client, "list --where", json!([songs[1]]));
    harness.app.page = Page::Tracks;
    harness.app.shared.stale = true;
    wait(&mut harness, |gui| idle(gui) && gui.browse.shown().len() == 2);
    ready(&mut harness);
    (client, harness)
}

fn ready(harness: &mut Harness<Gui>) {
    for _ in 0..4 {
        harness.settle();
        std::thread::sleep(Duration::from_millis(40));
    }
    wait(harness, |gui| !gui.shared.covers.is_loading());
    harness.leave();
    harness.settle();
}

fn pixels(harness: &Harness<Gui>, area: Rect) -> Vec<u32> {
    let shot = harness.snapshot();
    let rows = area.y as usize..(area.bottom() as usize).min(shot.height as usize);
    let columns = area.x as usize..(area.right() as usize).min(shot.width as usize);
    rows.flat_map(|y| columns.clone().map(move |x| (x, y)))
        .map(|(x, y)| shot.pixels[y * shot.width as usize + x] & 0x00ff_ffff)
        .collect()
}

/// The middle of the cover beside the name of the list.
fn head(harness: &Harness<Gui>) -> Vec<u32> {
    let labels = harness.all(Role::Label).into_iter().filter(|it| it.name() == Some("Mix"));
    let name = labels.map(|it| it.rect()).find(|area| area.x > SIDEBAR_ENDS).expect("the name of the list");
    pixels(harness, Rect::new(name.x - space::WIDE / 2.0 - 100.0, name.y, 80.0, 50.0))
}

/// Whether the own cover is there, `side` wide, in the sidebar or beside it.
fn has_own(harness: &Harness<Gui>, in_sidebar: bool, side: f32) -> bool {
    let (from, width) = if in_sidebar { (0.0, SIDEBAR_ENDS) } else { (SIDEBAR_ENDS, 2000.0) };
    let found = pixels(harness, Rect::new(from, 0.0, width, 2000.0));
    let count = found.into_iter().filter(|pixel| *pixel == OWN_COLOUR).count();
    count as f32 >= side * side * 0.8
}

#[test]
fn a_filter_does_not_change_the_cover_of_the_head() {
    let (_, mut harness) = start_with_cover(Value::Null);
    let before = head(&harness);
    filter_by(&mut harness, "genre:jazz");
    wait(&mut harness, |gui| idle(gui) && gui.browse.applied_filter == "genre:jazz");
    ready(&mut harness);
    assert_eq!(harness.app.browse.shown().len(), 1);
    assert!(head(&harness) == before, "“Two” alone has no cover, the playlist has");
}

#[test]
fn a_picture_of_its_own_is_everywhere() {
    let (client, mut harness) = start_with_cover(OWN.into());
    assert!(has_own(&harness, false, size::COVER_HEADER), "above the songs");
    assert!(has_own(&harness, true, size::COVER_SIDEBAR), "in the sidebar");
    harness.app.page = Page::Playlists;
    ready(&mut harness);
    assert!(has_own(&harness, false, size::COVER_CARD), "as a card");
    look_in_sizes(&mut harness, "cover-cards");
    harness.app.overview.look.view = View::Table;
    ready(&mut harness);
    assert!(has_own(&harness, false, size::COVER_ROW), "in the table");
    let yours = home::section("Yours", "playlists", &json!([mix(OWN.into())]));
    answer(&client, "home", home::page(&[yours]));
    harness.app.model.home.reload();
    harness.app.page = Page::Home;
    until(&mut harness, "Yours");
    ready(&mut harness);
    assert!(has_own(&harness, false, size::COVER_CARD), "on Home");
    let found = json!([{"kind": "playlists", "total": 1, "items": [{"name": "Mix", "tracks": 3, "file": "One.mp3"}]}]);
    answer(&client, "search", found);
    harness.shortcut(cpui::Shortcut::command('f'));
    harness.settle();
    harness.type_text("mix");
    harness.advance(Duration::from_millis(200));
    until(&mut harness, "for “mix”");
    ready(&mut harness);
    assert!(has_own(&harness, false, size::COVER_ROW), "in what a search finds");
}

#[test]
fn a_smart_playlist_has_its_picture_beside_the_rule() {
    let (client, mut harness) = start_smart();
    let built = json!({"name": "Built", "tracks": 4, "rule": "Built", "kind": "smart", "cover": OWN});
    answer(&client, "list", json!([built]));
    client.say(json!({"type": "library", "playlists": null}));
    wait(&mut harness, |gui| gui.shared.known_playlists().iter().any(|list| list.cover.is_some()));
    ready(&mut harness);
    assert!(has_own(&harness, false, size::COVER_ROW));
}

#[test]
fn a_picture_that_cannot_be_drawn_leaves_the_covers_of_the_songs() {
    let plain = head(&start_with_cover(Value::Null).1);
    for cover in ["/no/such/picture.png", concat!(env!("CARGO_MANIFEST_DIR"), "/Cargo.toml")] {
        assert!(head(&start_with_cover(cover.into()).1) == plain, "{cover}");
    }
}

/// Opens "Cover" in the menu of the playlist that is shown.
fn open_cover_menu(harness: &mut Harness<Gui>) {
    harness.click(Role::Button, "More");
    harness.settle();
    harness.click(Role::MenuItem, "Cover");
    harness.settle();
}

/// The file dialog opens, and this file is chosen in it.
fn choose_picture(harness: &mut Harness<Gui>, file: &'static str) {
    open_cover_menu(harness);
    let mut asked = harness.click(Role::MenuItem, "Choose a picture…").file_dialog.is_some();
    draw_until(harness, "the file dialog", |harness| {
        asked |= harness.output().file_dialog.is_some();
        asked
    });
    let run = harness.app.shared.questions.take_files().unwrap();
    harness.app.shared.send(Box::new(move |model, ui| run(model, ui, vec![file.into()])));
}

#[test]
fn a_picture_is_chosen_and_another_one_without_a_question() {
    for cover in [Value::Null, OWN.into()] {
        let (client, mut harness) = start_with_cover(cover);
        choose_picture(&mut harness, "/pictures/car.jpg");
        let lines = until_called(&client, &mut harness, "playlist cover");
        assert_eq!(lines, ["playlist cover --image=/pictures/car.jpg -- Mix"]);
        until(&mut harness, "Mix has its own cover now");
    }
}

#[test]
fn a_picture_that_is_refused_says_why_and_the_cover_stays() {
    let (client, mut harness) = start_with_cover(OWN.into());
    let why = "car.gif is no picture that can be a cover: take a JPEG, PNG or WebP.";
    let refused = json!({"ok": false, "data": null, "meta": {"warnings": []},
        "error": {"type": "UsageError", "message": why, "exit_code": 2}});
    client.answers.lock().unwrap().insert(0, ("playlist cover".into(), refused));
    choose_picture(&mut harness, "/pictures/car.gif");
    until(&mut harness, why);
    ready(&mut harness);
    assert!(has_own(&harness, false, size::COVER_HEADER));
}

#[test]
fn removing_the_picture_asks_as_it_cannot_be_undone() {
    let (client, mut harness) = start_with_cover(OWN.into());
    open_cover_menu(&mut harness);
    picture(&harness, "cover-menu");
    harness.click(Role::MenuItem, "Use the covers of the songs…");
    harness.settle();
    assert!(shows(&harness, "Use the covers of the songs for Mix?"));
    assert!(shows(&harness, "this cannot be undone"));
    harness.advance(Duration::from_secs(1));
    look_in_sizes(&mut harness, "cover-question");
    harness.click(Role::Button, "Cancel");
    harness.advance(Duration::from_secs(1));
    harness.settle();
    assert!(calls(&client).is_empty());
    open_cover_menu(&mut harness);
    harness.click(Role::MenuItem, "Use the covers of the songs…");
    harness.settle();
    assert!(shows(&harness, "Use the covers of the songs for Mix?"));
    harness.click(Role::Button, "Remove the picture");
    assert_eq!(until_called(&client, &mut harness, "playlist cover"), ["playlist cover --no-image -- Mix"]);
    until(&mut harness, "Mix shows the covers of its songs");
}

/// Tarab lists them again with their pictures, and the same file is drawn again.
#[test]
fn several_that_are_deleted_come_back_with_their_pictures_by_one_undo() {
    let list =
        |name: &str| json!({"name": name, "tracks": 2, "cover": OWN, "sort_name": name.to_lowercase()});
    let (all, left) = (json!([list("Bee"), list("Cat"), mix(Value::Null)]), json!([mix(Value::Null)]));
    let (client, mut harness) = open(&all);
    answer(&client, "playlist delete", json!({"deleted": ["Bee", "Cat"]}));
    answer(&client, "undo", json!({"undone": [{"playlist": "Bee"}, {"playlist": "Cat"}]}));
    ready(&mut harness);
    assert!(has_own(&harness, false, size::COVER_CARD));
    are_there(&client, &left);
    let names = args!["Bee", "Cat"];
    harness.app.shared.send(Box::new(|model, ui| model.on_playlists(ui, names, PlaylistsAction::Delete)));
    assert_eq!(until_called(&client, &mut harness, "playlist delete"), ["playlist delete -- Bee Cat"]);
    wait(&mut harness, |gui| idle(gui) && gui.shared.known_playlists().len() == 1);
    ready(&mut harness);
    assert!(!has_own(&harness, false, size::COVER_ROW));
    are_there(&client, &all);
    calls(&client);
    harness.click(Role::Button, "Undo");
    assert_eq!(until_called(&client, &mut harness, "undo"), ["undo -- Bee Cat"]);
    wait(&mut harness, |gui| idle(gui) && gui.shared.known_playlists().len() == 3);
    ready(&mut harness);
    for name in ["Bee", "Cat"] {
        let card = harness.get(Role::Button, name).rect();
        assert!(pixels(&harness, card).contains(&OWN_COLOUR), "{name}");
    }
}
