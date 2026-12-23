//! Songs that the pointer carries to a playlist or to what plays next.

use std::cell::RefCell;

use cpui::Rect;

use super::library::{Playlist, Source};
use super::picked::Picked;

/// What dropping something here does, or why it cannot be done.
pub type Says = Result<String, String>;

pub struct Dragged {
    pub picked: Picked,
    /// Written while the window is drawn, by what is under the pointer.
    over: RefCell<Option<(Rect, Says)>>,
}

impl Dragged {
    pub fn new(picked: Picked) -> Dragged {
        Dragged { picked, over: RefCell::default() }
    }

    /// What `playlist` says to them; `None` if they are from there.
    pub fn to(&self, playlist: &Playlist) -> Option<Says> {
        if matches!(&self.picked.source, Source::Playlist(name) if *name == playlist.name) {
            return None;
        }
        Some(match playlist.refusal() {
            Some(why) => Err(why.to_owned()),
            None => Ok(format!("Add to {}", playlist.name)),
        })
    }

    /// Notes that the pointer is over `area`, which `says` this.
    pub fn enter(&self, area: Rect, says: Says) {
        self.over.replace(Some((area, says)));
    }

    /// What the pointer is over in this frame.
    pub fn take_over(&self) -> Option<(Rect, Says)> {
        self.over.take()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::state::library::Kind;

    #[test]
    fn a_playlist_takes_songs_of_others_unless_musicctl_fills_it() {
        let dragged = Dragged::new(Picked::all(Source::Playlist("Gym".into())));
        let list = |name: &str, kind| Playlist { name: name.into(), kind, ..Playlist::default() };
        assert_eq!(dragged.to(&list("Gym", Kind::Own)), None);
        assert_eq!(dragged.to(&list("Mix", Kind::Own)), Some(Ok("Add to Mix".into())));
        assert!(matches!(dragged.to(&list("Best", Kind::Smart)), Some(Err(_))));
    }
}
