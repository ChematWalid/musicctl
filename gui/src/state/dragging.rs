//! What the pointer carries, and what takes it.

use std::cell::RefCell;

use cpui::{Rect, Ui};

use super::asked::SongAction;
use super::library::{Playlist, Source};
use super::model::Model;
use super::picked::Picked;
use super::playlists::Target;
use super::shared::Shared;

/// What a drop does.
#[derive(Clone, Debug, PartialEq)]
pub enum Deed {
    Add(Target),
    /// After all that was added to what plays next.
    Enqueue,
}

/// What dropping something here would do, in words too.
#[derive(Clone, Debug, PartialEq)]
pub struct Offer {
    pub says: String,
    pub deed: Deed,
}

/// That, or why it cannot be done.
pub type Says = Result<Offer, String>;

/// Something that what is dragged can be dropped on. This is all that each one says itself.
pub trait DropTarget {
    /// `None` if nothing happens here.
    fn takes(&self, dragged: &Dragged) -> Option<Says>;
}

pub struct Dragged {
    pub picked: Picked,
    /// Written while the window is drawn, by what is under the pointer.
    over: RefCell<Option<(Rect, Says)>>,
}

impl Dragged {
    pub fn new(picked: Picked) -> Dragged {
        Dragged { picked, over: RefCell::default() }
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

impl DropTarget for Playlist {
    fn takes(&self, dragged: &Dragged) -> Option<Says> {
        if matches!(&dragged.picked.source, Source::Playlist(name) if *name == self.name) {
            return None;
        }
        Some(match self.refusal() {
            Some(why) => Err(why.to_owned()),
            None => Ok(Offer {
                says: format!("Add to {}", self.name),
                deed: Deed::Add(Target::Existing(self.name.clone())),
            }),
        })
    }
}

/// Where a playlist is made of what is dropped.
pub struct NewPlaylist;

impl DropTarget for NewPlaylist {
    fn takes(&self, _: &Dragged) -> Option<Says> {
        Some(Ok(Offer { says: "Add to a new playlist".into(), deed: Deed::Add(Target::New) }))
    }
}

/// What plays next.
pub struct UpNext {
    /// Something is in a player.
    pub runs: bool,
}

impl DropTarget for UpNext {
    fn takes(&self, _: &Dragged) -> Option<Says> {
        let offer = || Offer { says: "Add to the queue".into(), deed: Deed::Enqueue };
        Some(self.runs.then(offer).ok_or_else(|| "Nothing is playing".into()))
    }
}

impl Shared {
    /// Lets go of what is dragged, which does `deed`. The only way in which a drop is carried out.
    pub fn let_go(&mut self, ui: &mut Ui<'_>, deed: Deed) {
        if let Some(dragged) = self.dragged.take() {
            self.later(ui, move |model, ui| model.carry_out(ui, &dragged, deed));
        }
    }
}

impl Model {
    fn carry_out(&mut self, ui: &mut Ui<'_>, dragged: &Dragged, deed: Deed) {
        let action = match deed {
            Deed::Add(target) => SongAction::Add(target),
            Deed::Enqueue => SongAction::Queue,
        };
        self.on_songs(ui, &dragged.picked, action);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::state::library::Kind;

    #[test]
    fn a_playlist_takes_songs_of_others_unless_tarab_fills_it() {
        let dragged = Dragged::new(Picked::all(Source::Playlist("Gym".into())));
        let list = |name: &str, kind| Playlist { name: name.into(), kind, ..Playlist::default() };
        assert_eq!(list("Gym", Kind::Own).takes(&dragged), None);
        let offer = list("Mix", Kind::Own).takes(&dragged).unwrap().unwrap();
        assert_eq!(offer.says, "Add to Mix");
        assert_eq!(offer.deed, Deed::Add(Target::Existing("Mix".into())));
        assert!(matches!(list("Best", Kind::Smart).takes(&dragged), Some(Err(_))));
    }
}
