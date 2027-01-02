//! Several playlists at once, as cards and in the table: the same for both.

use cpui::{Key, Shortcut};

use super::all_playlists::{are_there, open};
use super::dragging::{carry, target};
use super::features::{answer, until_called};
use super::updates::pictures;
use super::*;
use crate::state::overview::View;
use crate::state::playlist_order::PlaylistKey;
use crate::state::sorting::Order;

const NAMES: [&str; 6] = ["Ant", "Bee", "Cat", "Dog", "Elk", "Fox"];

fn lists(names: &[&str]) -> Value {
    names.iter().map(|name| json!({"name": name, "tracks": 2, "sort_name": name.to_lowercase()})).collect()
}

/// The page with both views, one after the other.
fn both(test: impl Fn(&Fake, &mut Harness<Gui>, View)) {
    for view in [View::Cards, View::Table] {
        let (client, mut harness) = open(&lists(&NAMES));
        harness.app.model.overview.look.view = view;
        harness.settle();
        test(&client, &mut harness, view);
    }
}

fn place(harness: &Harness<Gui>, view: View, name: &str) -> (f32, f32) {
    match view {
        View::Cards => harness.get(Role::Button, name).center(),
        View::Table => {
            let known = harness.app.shared.playlists.value.as_deref().unwrap();
            let shown = harness.app.model.overview.shown(known, None);
            let row = shown.iter().position(|playlist| playlist.name == name).unwrap();
            harness.all(Role::Row)[row].center()
        }
    }
}

fn click(harness: &mut Harness<Gui>, view: View, name: &str) {
    let at = place(harness, view, name);
    harness.click_at(at);
    harness.settle();
}

fn with_ctrl(harness: &mut Harness<Gui>, view: View, name: &str) {
    harness.hold_command(true);
    click(harness, view, name);
    harness.hold_command(false);
    harness.settle();
}

fn with_shift(harness: &mut Harness<Gui>, view: View, name: &str) {
    harness.hold_shift(true);
    click(harness, view, name);
    harness.hold_shift(false);
    harness.settle();
}

fn selected(harness: &Harness<Gui>) -> Vec<String> {
    let known = harness.app.shared.playlists.value.as_deref().unwrap();
    let overview = &harness.app.model.overview;
    let shown = overview.shown(known, None);
    overview.selection.iter().map(|&row| shown[row].name.clone()).collect()
}

#[test]
fn clicks_and_keys_select_several() {
    both(|_, harness, view| {
        click(harness, view, "Bee");
        assert_eq!(selected(harness), ["Bee"]);
        assert!(!shows(harness, "1 playlist selected"), "one that is clicked has no bar");
        with_shift(harness, view, "Dog");
        assert_eq!(selected(harness), ["Bee", "Cat", "Dog"]);
        assert!(shows(harness, "3 playlists selected"));
        with_ctrl(harness, view, "Cat");
        with_ctrl(harness, view, "Fox");
        assert_eq!(selected(harness), ["Bee", "Dog", "Fox"]);
        harness.shortcut(Shortcut::parse("mod-space").unwrap());
        harness.settle();
        assert_eq!(selected(harness), ["Bee", "Dog"]);
        harness.shortcut(Shortcut::command('a'));
        harness.settle();
        assert!(shows(harness, "6 playlists selected"));
        harness.key(Key::Escape);
        harness.settle();
        assert!(selected(harness).is_empty() && harness.app.page == Page::Playlists);
    });
}

#[test]
fn shift_and_an_arrow_select_the_next_too() {
    both(|_, harness, view| {
        click(harness, view, "Bee");
        let key = if view == View::Cards { "shift-right" } else { "shift-down" };
        harness.shortcut(Shortcut::parse(key).unwrap());
        harness.settle();
        assert_eq!(selected(harness), ["Bee", "Cat"]);
    });
}

#[test]
fn a_sort_keeps_them_and_what_a_filter_hides_is_let_go() {
    both(|client, harness, view| {
        click(harness, view, "Ant");
        with_ctrl(harness, view, "Cat");
        harness.app.model.overview.look.order = Order { key: PlaylistKey::Name, reversed: true };
        harness.settle();
        assert_eq!(selected(harness), ["Cat", "Ant"]);
        harness.app.model.overview.filter = "a".into();
        harness.settle();
        harness.app.model.overview.filter = "ca".into();
        harness.settle();
        assert!(shows(harness, "1 playlist selected"));
        calls(client);
        harness.click(Role::Button, "Delete");
        assert_eq!(until_called(client, harness, "playlist delete")[0], "playlist delete -- Cat");
    });
}

#[test]
fn delete_takes_all_of_them_and_one_undo_brings_them_back() {
    both(|client, harness, view| {
        answer(client, "playlist delete", json!({"deleted": ["Bee", "Cat"]}));
        answer(client, "undo", json!({"undone": [{"playlist": "Bee"}, {"playlist": "Cat"}]}));
        click(harness, view, "Bee");
        with_shift(harness, view, "Cat");
        are_there(client, &lists(&["Ant", "Dog", "Elk", "Fox"]));
        calls(client);
        harness.key(Key::Delete);
        assert_eq!(until_called(client, harness, "playlist delete")[0], "playlist delete -- Bee Cat");
        wait(harness, |gui| idle(gui) && gui.shared.known_playlists().len() == 4);
        harness.settle();
        assert!(shows(harness, "Deleted 2 playlists. Their songs stay in the library."));
        assert_eq!(selected(harness), ["Dog"], "the one that took their place");
        if view == View::Cards {
            let focused = harness.focused().and_then(|it| it.name().map(str::to_owned));
            assert_eq!(focused.as_deref(), Some("Dog"));
        }
        calls(client);
        harness.click(Role::Button, "Undo");
        assert_eq!(until_called(client, harness, "undo")[0], "undo -- Bee Cat");
    });
}

#[test]
fn the_bar_does_it_with_all_of_them() {
    both(|client, harness, view| {
        let chosen = |harness: &mut Harness<Gui>, button: &str, item: Option<&str>, command: &str| {
            click(harness, view, "Ant");
            with_ctrl(harness, view, "Cat");
            calls(client);
            harness.click(Role::Button, button);
            harness.settle();
            if let Some(item) = item {
                harness.click(Role::MenuItem, item);
            }
            let line = until_called(client, harness, command).pop().unwrap();
            wait(harness, idle);
            harness.settle();
            line
        };
        let songs = r#"query -- list --repeats -- "Ant" "Cat""#;
        let play = chosen(harness, "Play 2 playlists", None, "query");
        assert_eq!(play, format!("{songs} | play --background"));
        let add = chosen(harness, "Add to…", Some("Dog"), "query");
        assert_eq!(add, format!("{songs} | add -- \"Dog\""));
        let queue = chosen(harness, "More", Some("Add to the queue"), "query");
        assert_eq!(queue, format!("{songs} | play --background --queue"));
        let pin = chosen(harness, "More", Some("Pin to the top"), "playlist pin");
        assert_eq!(pin, "playlist pin -- Ant Cat");
    });
}

#[test]
fn the_menu_is_about_all_that_are_selected() {
    both(|client, harness, view| {
        click(harness, view, "Ant");
        with_ctrl(harness, view, "Cat");
        let at = place(harness, view, "Cat");
        harness.secondary_click_at(at);
        harness.settle();
        assert!(harness.find(Role::MenuItem, "Rename…").is_none());
        calls(client);
        harness.click(Role::MenuItem, "Delete");
        assert_eq!(until_called(client, harness, "playlist delete")[0], "playlist delete -- Ant Cat");
        wait(harness, idle);
        let at = place(harness, view, "Fox");
        harness.secondary_click_at(at);
        harness.settle();
        assert!(harness.find(Role::MenuItem, "Rename…").is_some(), "one that is not selected is alone");
    });
}

#[test]
fn the_check_mark_of_a_card_selects_it_too() {
    let (_, mut harness) = open(&lists(&NAMES));
    for name in ["Ant", "Cat"] {
        assert!(harness.find(Role::CheckBox, &format!("Select {name}")).is_none());
        let card = harness.get(Role::Button, name).center();
        harness.move_to(card);
        harness.settle();
        harness.click(Role::CheckBox, &format!("Select {name}"));
        harness.settle();
    }
    assert_eq!(selected(&harness), ["Ant", "Cat"]);
    let mark = harness.get(Role::CheckBox, "Select Cat").rect();
    harness.click_at((mark.x - 4.0, mark.y - 4.0));
    harness.settle();
    assert_eq!(selected(&harness), ["Ant"], "beside the mark is still the mark");
    let card = harness.get(Role::Button, "Ant");
    assert!(card.node.description().is_some_and(|about| about.starts_with("Selected. ")));
}

#[test]
fn playlists_are_dragged_together_and_give_their_songs() {
    both(|client, harness, view| {
        click(harness, view, "Ant");
        with_ctrl(harness, view, "Cat");
        let (from, own) = (place(harness, view, "Cat"), place(harness, view, "Ant"));
        carry(harness, from, own);
        assert!(shows(harness, "The songs of 2 playlists") && shows(harness, "Already in Ant"));
        harness.release_at(own);
        harness.settle();
        assert!(harness.app.shared.dragged.is_none());
        assert_eq!(selected(harness), ["Ant", "Cat"], "carrying selects nothing");
        let places = [place(harness, view, "Dog"), target(harness, "Dog")];
        for to in places {
            calls(client);
            let from = place(harness, view, "Cat");
            carry(harness, from, to);
            assert!(shows(harness, "Add to Dog"));
            harness.release_at(to);
            let line = until_called(client, harness, "query").pop().unwrap();
            assert_eq!(line, r#"query -- list --repeats -- "Ant" "Cat" | add -- "Dog""#);
            wait(harness, idle);
        }
    });
}

#[test]
fn one_that_is_not_selected_goes_alone() {
    both(|client, harness, view| {
        click(harness, view, "Ant");
        let (from, to) = (place(harness, view, "Elk"), target(harness, "Dog"));
        calls(client);
        carry(harness, from, to);
        assert!(shows(harness, "The songs of Elk"));
        harness.release_at(to);
        let line = until_called(client, harness, "query").pop().unwrap();
        assert_eq!(line, r#"query -- list --repeats -- "Elk" | add -- "Dog""#);
    });
}

#[test]
fn the_bar_fits_in_every_size() {
    both(|_, harness, view| {
        click(harness, view, "Ant");
        with_ctrl(harness, view, "Cat");
        let name = if view == View::Cards { "selected-cards" } else { "selected-table" };
        pictures(harness, name, |harness| {
            let end = harness.get(Role::Button, "Up next").rect().y;
            for button in ["Play 2 playlists", "Add to…", "More", "Delete", "Clear the selection"] {
                let place = harness.get(Role::Button, button).rect();
                assert!(place.y > 0.0 && place.bottom() <= end, "{button}: {place:?}, the player at {end}");
            }
        });
    });
}

#[test]
fn push_export_and_undo_say_how_many() {
    let (client, mut harness) = open(&lists(&NAMES));
    click(&mut harness, View::Cards, "Ant");
    with_shift(&mut harness, View::Cards, "Cat");
    for (item, says) in [("Push to YouTube Music…", "Ant, Bee, Cat"), ("Export…", "Export 3 playlists")] {
        harness.click(Role::Button, "More");
        harness.settle();
        harness.click(Role::MenuItem, item);
        harness.settle();
        assert!(shows(&harness, says), "{item}");
        harness.key(Key::Escape);
        harness.settle();
        assert_eq!(selected(&harness).len(), 3, "Escape closes only the dialog");
    }
    let all = json!({"undone": [{"playlist": "Ant"}, {"playlist": "Bee"}, {"playlist": "Cat"}]});
    answer(&client, "undo", all);
    harness.key(Key::Delete);
    until_called(&client, &mut harness, "playlist delete");
    wait(&mut harness, idle);
    harness.click(Role::Button, "Undo");
    wait(&mut harness, idle);
    assert!(shows(&harness, "Undid the last change of 3 playlists"));
}
