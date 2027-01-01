//! What the pointer carries, and what takes it.

use std::cell::RefCell;
use std::collections::BTreeSet;

use cpui::{Rect, Ui};

use super::asked::SongAction;
use super::library::Playlist;
use super::model::Model;
use super::picked::Picked;
use super::placing::Placed;
use super::playlists::Target;
use super::selection::Selected;
use super::shared::Shared;

/// What a drop does.
#[derive(Clone, Debug, PartialEq)]
pub enum Deed {
    Add(Target),
    /// The same, and out of the playlist that they are from.
    MoveInto(Target),
    /// Into this playlist, at a place that is asked for; out of the other one if it `moves`.
    Ask {
        into: String,
        moves: bool,
    },
    /// After all that was added to what plays next.
    Enqueue,
    /// Before this place of the list that it is from, counted from 0.
    Reorder(usize),
}

/// What dropping something here would do, in words too.
#[derive(Clone, Debug, PartialEq)]
pub struct Offer {
    pub says: String,
    /// What a key would change about it.
    pub hint: Option<&'static str>,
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
    /// Shift is held: what is let go now leaves where it was.
    pub moves: bool,
    /// Ctrl is held: it is asked where in a playlist that goes.
    pub asks: bool,
    /// Written while the window is drawn, by what is under the pointer. It lights up if it is an area.
    over: RefCell<Option<(Option<Rect>, Says)>>,
}

impl Dragged {
    pub fn new(picked: Picked) -> Dragged {
        Dragged { picked: Some(picked.clone()), ..Dragged::named(picked.name()) }
    }

    /// Something that only its own list knows.
    pub fn named(name: String) -> Dragged {
        Dragged { name, picked: None, home: None, moves: false, asks: false, over: RefCell::default() }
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

    /// Whether it is from the playlist `name`.
    fn is_from(&self, name: &str) -> bool {
        self.picked.as_ref().is_some_and(|picked| picked.is_from(name))
    }

    /// What `target`, which people call `name`, says to it. A new one has no places to choose from.
    fn into_playlist(&self, target: Target, name: &str) -> Says {
        let can_leave = matches!(self.home, Some(Home::Playlist(..)));
        let moves = can_leave && self.moves;
        let verb = if moves { "Move" } else { "Add" };
        let (hint, deed) = match (target, self.asks) {
            (Target::Existing(into), true) => (Some("You choose the place next"), Deed::Ask { into, moves }),
            (target, _) => {
                let hint = match (&target, can_leave && !moves) {
                    (Target::Existing(_), true) => Some("Hold Shift to move, Ctrl to choose the place"),
                    (Target::Existing(_), false) => Some("Hold Ctrl to choose the place"),
                    (Target::New, true) => Some("Hold Shift to move"),
                    (Target::New, false) => None,
                };
                (hint, if moves { Deed::MoveInto(target) } else { Deed::Add(target) })
            }
        };
        let offer = Offer { says: format!("{verb} to {name}"), hint, deed };
        if moves { Ok(offer) } else { self.if_known(|| offer) }
    }

    /// `offer`, for what takes only songs of the library.
    fn if_known(&self, offer: impl FnOnce() -> Offer) -> Says {
        self.picked.as_ref().map(|_| offer()).ok_or_else(|| "It is not in your library".into())
    }
}

/// Playlists in a list of them: what is carried are their songs.
impl Draggable for [&Playlist] {
    fn carries(&self, rows: &BTreeSet<usize>) -> Option<Dragged> {
        let chosen = rows.iter().filter_map(|&row| self.get(row)).filter(|playlist| playlist.tracks > 0);
        let names: Vec<_> = chosen.map(|playlist| playlist.name.clone()).collect();
        let picked = (!names.is_empty()).then(|| Picked::playlists(names))?;
        Some(Dragged { name: format!("The songs of {}", picked.name()), ..Dragged::new(picked) })
    }
}

impl DropTarget for Playlist {
    fn takes(&self, dragged: &Dragged, _: Option<usize>) -> Option<Says> {
        Some(if dragged.is_from(&self.name) {
            Err(format!("Already in {}", self.name))
        } else if let Some(why) = self.refusal() {
            Err(why.to_owned())
        } else {
            dragged.into_playlist(Target::Existing(self.name.clone()), &self.name)
        })
    }
}

/// Where a playlist is made of what is dropped.
pub struct NewPlaylist;

impl DropTarget for NewPlaylist {
    fn takes(&self, dragged: &Dragged, _: Option<usize>) -> Option<Says> {
        Some(dragged.into_playlist(Target::New, "a new playlist"))
    }
}

/// What plays next.
pub struct UpNext {
    /// Something is in a player.
    pub runs: bool,
}

impl DropTarget for UpNext {
    fn takes(&self, dragged: &Dragged, _: Option<usize>) -> Option<Says> {
        let offer = || Offer { says: "Add to the queue".into(), hint: None, deed: Deed::Enqueue };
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
            Deed::MoveInto(target) => return self.move_into(ui, dragged, target),
            Deed::Ask { into, moves } => return self.ask_where(ui, dragged, into, moves),
        };
        if let Some(picked) = &dragged.picked {
            self.on_songs(ui, picked, action);
        }
    }

    fn move_into(&mut self, ui: &mut Ui<'_>, dragged: &Dragged, target: Target) {
        if let Some(Home::Playlist(name, entries)) = &dragged.home {
            self.browse.move_into(ui, &mut self.shared, (name, entries), target, None);
        }
    }

    fn ask_where(&mut self, ui: &mut Ui<'_>, dragged: &Dragged, into: String, moves: bool) {
        let what = match (&dragged.home, &dragged.picked) {
            (Some(Home::Playlist(name, entries)), _) if moves => Placed::Moved(name.clone(), entries.clone()),
            (_, Some(picked)) => Placed::Added(picked.clone()),
            _ => return,
        };
        self.ask_place(ui, what, into);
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
    use crate::state::library::{Kind, Source};

    fn list(name: &str, kind: Kind) -> Playlist {
        Playlist { name: name.into(), kind, ..Playlist::default() }
    }

    fn says(to: &impl DropTarget, dragged: &Dragged) -> String {
        match to.takes(dragged, None) {
            Some(Ok(Offer { says, hint: Some(hint), .. })) => format!("{says}. {hint}"),
            Some(Ok(Offer { says, .. })) => says,
            Some(Err(why)) => format!("No: {why}"),
            None => String::new(),
        }
    }

    /// What is dragged, and what a playlist, the plus and what plays next say to it.
    #[test]
    fn each_target_says_what_it_does_or_why_not() {
        let from = |source| Dragged::new(Picked::all(source));
        let gym = || Source::Playlist("Gym".into());
        let entry = || from(gym()).from(Home::Playlist("Gym".into(), Selected::default()));
        let moved = Dragged { moves: true, ..entry() };
        let to = [list("Gym", Kind::Own), list("Mix", Kind::Own), list("Best", Kind::Smart)];
        let all = |dragged: &Dragged| {
            let lists = to.iter().map(|to| says(to, dragged));
            lists
                .chain([says(&NewPlaylist, dragged), says(&UpNext { runs: true }, dragged)])
                .collect::<Vec<_>>()
        };
        let filled = "No: Its rule fills this playlist";
        let (own, queue) = ("No: Already in Gym", "Add to the queue");
        assert_eq!(
            all(&entry()),
            [
                own,
                "Add to Mix. Hold Shift to move, Ctrl to choose the place",
                filled,
                "Add to a new playlist. Hold Shift to move",
                queue
            ]
        );
        let (place, next) = ("Hold Ctrl to choose the place", "You choose the place next");
        assert_eq!(
            all(&moved),
            [own, &format!("Move to Mix. {place}"), filled, "Move to a new playlist", queue]
        );
        let asked = Dragged { asks: true, ..entry() };
        let new = "Add to a new playlist. Hold Shift to move";
        assert_eq!(all(&asked), [own, &format!("Add to Mix. {next}"), filled, new, queue]);
        let library = Dragged { moves: true, ..from(Source::Library) };
        assert_eq!(
            all(&library),
            [
                &format!("Add to Gym. {place}"),
                &format!("Add to Mix. {place}"),
                filled,
                "Add to a new playlist",
                queue
            ]
        );
        let unknown = "No: It is not in your library";
        assert_eq!(all(&Dragged::named("Radio".into())), [unknown, unknown, filled, unknown, unknown]);
        assert_eq!(says(&UpNext { runs: false }, &entry()), "No: Nothing is playing");
    }
}
