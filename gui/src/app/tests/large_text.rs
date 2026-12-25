//! The text size of the system, and small windows: nothing is cut, covered or out of reach.

use super::*;

fn enlarged(harness: &mut Harness<Gui>, scale: f32) {
    harness.ctx.set_system_text_scale(scale);
    harness.settle();
}

fn width(harness: &Harness<Gui>, role: Role, name: &str) -> f32 {
    harness.all(role).into_iter().find(|it| it.name() == Some(name)).unwrap().rect().w
}

#[test]
fn a_name_that_leads_on_grows_as_much_as_other_text() {
    let (_, mut harness) = start();
    let usual = width(&harness, Role::Link, "A");
    enlarged(&mut harness, 1.5);
    let large = width(&harness, Role::Link, "A");
    assert!((large / usual - 1.5).abs() < 0.1, "{usual} became {large}");
}

#[test]
fn what_has_words_in_it_grows_with_them() {
    let (_, mut harness) = start();
    let sort = |harness: &Harness<Gui>| {
        let all = harness.all(Role::Button);
        all.iter().find(|it| it.name().is_some_and(|name| name.starts_with("Sort: "))).unwrap().rect().w
    };
    let (usual, row) = (sort(&harness), harness.all(Role::Row)[0].rect().h);
    enlarged(&mut harness, 2.0);
    assert!((sort(&harness) - 2.0 * usual).abs() < 0.1);
    assert!(harness.all(Role::Row)[0].rect().h > row);
}

#[test]
fn a_long_word_does_not_push_the_heart_into_the_lyrics() {
    let (client, mut harness) = start_lyrics(1.0);
    harness.resize(size::WINDOW_MIN.0, size::WINDOW_MIN.1);
    client.say(
        json!({"type": "player", "player": "mpv", "state": "playing", "file": "Song.mp3", "position": 1.0,
        "duration": 200.0, "title": "Donaudampfschifffahrtsgesellschaft"}),
    );
    wait(&mut harness, |gui| gui.player.now.title.as_deref().is_some_and(|title| title.starts_with("Donau")));
    harness.advance(Duration::from_secs(1));
    let hearts = harness.all(Role::Button).into_iter().filter(|it| it.name() == Some("Like"));
    let heart = hearts.map(|it| it.rect()).min_by(|a, b| a.y.total_cmp(&b.y)).unwrap();
    let line = harness.get(Role::Link, "Line 1").rect();
    assert!(heart.right() <= line.x, "{heart:?} is on {line:?}");
}

#[test]
fn the_end_of_a_menu_that_is_higher_than_the_window_can_be_reached() {
    let (_, mut harness) = start();
    harness.resize(size::WINDOW_MIN.0, size::WINDOW_MIN.1);
    enlarged(&mut harness, 2.0);
    harness.secondary_click_at(harness.all(Role::Row)[1].center());
    harness.settle();
    let first = harness.all(Role::MenuItem)[0].rect();
    assert!(first.y >= 0.0, "{first:?}");
    harness.scroll_at((first.x + 20.0, first.y + 20.0), 0.0, 5000.0);
    harness.settle();
    let last = harness.all(Role::MenuItem).pop().unwrap().rect();
    assert!(last.bottom() <= size::WINDOW_MIN.1, "{last:?}");
}
