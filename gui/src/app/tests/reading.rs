//! The first reading of the library, on every page that waits for it.

use super::features::until;
use super::*;
use crate::state::loaded::Loaded;

const READ: &str = "Reading your library: 800 of 2,168 songs. This happens once.";

/// An answer that never comes.
fn waits<T>() -> Loaded<T> {
    let mut slot = Loaded::default();
    slot.begin();
    slot
}

#[test]
fn every_page_that_waits_says_how_far_the_library_is_read() {
    let (client, mut harness) = start();
    for page in [Page::Home, Page::Tracks, Page::Artists, Page::Albums, Page::Stats, Page::Playlists] {
        let model = &mut harness.app.model;
        model.home.page = waits();
        model.browse.tracks = waits();
        model.collections.artists.rows = waits();
        model.collections.albums.rows = waits();
        model.stats.overview = waits();
        model.shared.playlists = waits();
        model.shared.reading.over();
        model.page = page;
        harness.frame();
        assert!(!shows(&harness, "Reading your library"), "{page:?}: nothing was heard");

        client.say(json!({"type": "reading", "done": 800, "total": 2168}));
        until(&mut harness, READ);

        harness.advance(Duration::from_secs(6));
        harness.frame();
        assert!(!shows(&harness, READ), "{page:?}: it is over, or nobody knows");
    }
}
