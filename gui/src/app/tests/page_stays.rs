//! What comes and goes by itself moves nothing that somebody may be about to press.

use cpui::Rect;

use super::suggestions::{hold, job};
use super::*;
use crate::state::jobs::Job;
use crate::state::window::Window;

/// Where these are now.
fn places(harness: &Harness<Gui>, wanted: &[(Role, &str)]) -> Vec<Rect> {
    wanted
        .iter()
        .map(|(role, name)| harness.all(*role).iter().find(|it| it.name() == Some(name)).unwrap().rect())
        .collect()
}

/// Looks at the places before, during and after a job, and while musicctl does not answer.
fn nothing_moves(client: &Fake, harness: &mut Harness<Gui>, wanted: &[(Role, &str)]) {
    harness.settle();
    let before = places(harness, wanted);
    hold(client);
    harness.app.shared.send(Box::new(|model, ui| model.shared.run(ui, "Tidy up", vec!["sync".into()])));
    job(harness, |job| job.result.is_none());
    harness.app.shared.offline = Some("It does not answer".into());
    for _ in 0..5 {
        harness.frame();
    }
    assert_eq!(places(harness, wanted), before, "while it runs");
    harness.get(Role::Button, "Show activity");
    picture(harness, &format!("work-{}-{}", harness.snapshot().width, harness.snapshot().height));
    harness.app.shared.offline = None;
    client.say(json!({"type": "finished", "job": 1, "envelope": {"ok": true, "data": {}, "meta": {}}}));
    wait(harness, |gui| gui.shared.jobs.running() == 0);
    assert_eq!(places(harness, wanted), before, "after it");
}

const BELOW: (Role, &str) = (Role::Link, "Settings");
const PLAYLIST: (Role, &str) = (Role::Link, "Other");

#[test]
fn a_job_does_not_move_the_guide() {
    let (client, mut harness) = start();
    harness.app.page = Page::Setup;
    let next = (Role::Button, "Next");
    draw_until(&mut harness, "the guide", |harness| harness.find(next.0, next.1).is_some());
    nothing_moves(&client, &mut harness, &[next, BELOW, PLAYLIST]);
}

#[test]
fn a_job_does_not_move_a_list_or_the_sidebar() {
    for (width, height) in [(1200, 760), (1200, 500), (700, 760), (700, 500)] {
        let (client, mut harness) = start();
        harness.resize(width, height);
        nothing_moves(
            &client,
            &mut harness,
            &[(Role::Link, "Home"), (Role::Button, "New or import"), PLAYLIST, BELOW],
        );
        harness.click(Role::Link, "Library");
        harness.settle();
        let rows =
            |harness: &Harness<Gui>| harness.all(Role::Row).iter().map(|row| row.rect()).collect::<Vec<_>>();
        let before = rows(&harness);
        harness.app.shared.offline = Some("It does not answer".into());
        harness.settle();
        assert!(!before.is_empty());
        assert_eq!(rows(&harness), before, "{width} x {height}");
    }
}

#[test]
fn work_is_shown_and_cancelled_in_the_sidebar() {
    let (client, mut harness) = start();
    hold(&client);
    harness.app.shared.send(Box::new(|model, ui| model.shared.run(ui, "Tidy up", vec!["sync".into()])));
    job(&mut harness, Job::can_cancel);
    harness.click(Role::Button, "Cancel Tidy up");
    assert!(harness.app.shared.jobs.all()[0].cancelled);
    harness.click(Role::Button, "Show activity");
    wait_for_page(&mut harness, Page::Activity);
}

fn wait_for_page(harness: &mut Harness<Gui>, page: Page) {
    draw_until(harness, "the page", |harness| harness.app.page == page);
}

#[test]
fn the_guide_goes_on_where_it_was_left() {
    for (guide, page) in [(0, Page::Home), (4, Page::Setup)] {
        let mut window = Window::default();
        (window.state.page, window.state.guide) = (Page::Setup, guide);
        let (model, _) = Model::new(Arc::new(Fake::default()), window);
        assert_eq!((model.page, model.setup.step), (page, guide));
    }
}
