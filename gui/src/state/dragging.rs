//! What the pointer carries, and what takes it.

use std::cell::RefCell;
use std::collections::BTreeSet;

use cpui::{Rect, Ui};

use super::asked::SongAction;
use super::library::{Playlist, Source};
use super::model::Model;
use super::picked::Picked;
use super::playlists::Target;
use super::selection::Selected;
use super::shared::Shared;

/// What a drop does.
#[derive(Clone, Debug, PartialEq)]
pub enum Deed {
    Add(Target),
    /// After all that was added to what plays next.
    Enqueue,
    /// Before this place of the list that it is from, counted from 0.
    Reorder(usize),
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
    /// `gap` is the one between rows, for a list. `None` if nothing happens here.
    fn takes(&self, dragged: &Dragged, gap: Option<usize>) -> Option<Says>;

    /// The gap of a list, nearest to `gap`, that takes something.
    fn nearest(&self, gap: usize) -> usize {
        gap
    }
}

/// A list whose rows the pointer can carry. This is all that each one says itself.
pub trait Draggable {
    /// `None` if nothing in these `rows` can be carried.
    fn carries(&self, rows: &BTreeSet<usize>) -> Option<Dragged>;

    /// What hangs on the pointer that began to drag this `row`: all that are `selected`, if it is one of them.
    fn lift(&self, row: usize, selected: &BTreeSet<usize>) -> Option<Dragged> {
        if selected.contains(&row) { self.carries(selected) } else { self.carries(&[row].into()) }
    }
}

/// A list with an order that the user can change, and which of its entries are dragged. By what they are, not by their
/// rows: the list may change meanwhile.
#[derive(Clone, Debug, PartialEq)]
pub enum Home {
    Playlist(String, Selected),
    Queue(Selected),
}

pub struct Dragged {
    /// What people call it.
    pub name: String,
    /// `None` if the library has none of it.
    pub picked: Option<Picked>,
    pub home: Option<Home>,
    /// Written while the window is drawn, by what is under the pointer. It lights up if it is an area.
    over: RefCell<Option<(Option<Rect>, Says)>>,
}

impl Dragged {
    pub fn new(picked: Picked) -> Dragged {
        Dragged { picked: Some(picked.clone()), ..Dragged::named(picked.name()) }
    }

    /// Something that only its own list knows.
    pub fn named(name: String) -> Dragged {
        Dragged { name, picked: None, home: None, over: RefCell::default() }
    }

    pub fn from(self, home: Home) -> Dragged {
        Dragged { home: Some(home), ..self }
    }

    /// Notes that the pointer is over something, maybe an `area` of its own, which `says` this.
    pub fn enter(&self, area: Option<Rect>, says: Says) {
        self.over.replace(Some((area, says)));
    }

    /// What the pointer is over in this frame.
    pub fn take_over(&self) -> Option<(Option<Rect>, Says)> {
        self.over.take()
    }

    /// `offer`, for what takes only songs of the library.
    fn if_known(&self, offer: impl FnOnce() -> Offer) -> Says {
        self.picked.as_ref().map(|_| offer()).ok_or_else(|| "It is not in your library".into())
    }
}

impl DropTarget for Playlist {
    fn takes(&self, dragged: &Dragged, _: Option<usize>) -> Option<Says> {
        let source = dragged.picked.as_ref().map(|picked| &picked.source);
        if matches!(source, Some(Source::Playlist(name)) if *name == self.name) {
            return None;
        }
        Some(match self.refusal() {
            Some(why) => Err(why.to_owned()),
            None => dragged.if_known(|| Offer {
                says: format!("Add to {}", self.name),
                deed: Deed::Add(Target::Existing(self.name.clone())),
            }),
        })
    }
}

/// Where a playlist is made of what is dropped.
pub struct NewPlaylist;

impl DropTarget for NewPlaylist {
    fn takes(&self, dragged: &Dragged, _: Option<usize>) -> Option<Says> {
        let offer = || Offer { says: "Add to a new playlist".into(), deed: Deed::Add(Target::New) };
        Some(dragged.if_known(offer))
    }
}

/// What plays next.
pub struct UpNext {
    /// Something is in a player.
    pub runs: bool,
}

impl DropTarget for UpNext {
    fn takes(&self, dragged: &Dragged, _: Option<usize>) -> Option<Says> {
        let offer = || Offer { says: "Add to the queue".into(), deed: Deed::Enqueue };
        Some(if self.runs { dragged.if_known(offer) } else { Err("Nothing is playing".into()) })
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
            Deed::Reorder(gap) => return self.reorder(ui, dragged, gap),
        };
        if let Some(picked) = &dragged.picked {
            self.on_songs(ui, picked, action);
        }
    }

    fn reorder(&mut self, ui: &Ui<'_>, dragged: &Dragged, gap: usize) {
        match &dragged.home {
            Some(Home::Playlist(name, entries)) => {
                self.browse.reorder(ui, &mut self.shared, (name, entries), gap);
            }
            Some(Home::Queue(entries)) => self.queue.reorder(ui, &self.shared, entries, gap),
            None => {}
        }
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
        assert_eq!(list("Gym", Kind::Own).takes(&dragged, None), None);
        let offer = list("Mix", Kind::Own).takes(&dragged, None).unwrap().unwrap();
        assert_eq!(offer.says, "Add to Mix");
        assert_eq!(offer.deed, Deed::Add(Target::Existing("Mix".into())));
        assert!(matches!(list("Best", Kind::Smart).takes(&dragged, None), Some(Err(_))));
    }
}
