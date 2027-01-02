//! What can be done with each kind of thing: one menu for it, wherever it is and however it is opened.

pub mod known;
mod open;
mod panel;
pub mod player;
pub mod playlist;
pub mod playlists;
pub mod rows;
pub mod song;
pub mod targets;
pub mod thing;

use cpui::{Element, IconName, MenuItem, Shortcut, Ui};

pub use self::open::{Shown, Spot, menu_button, menu_on};
use crate::nav::{Command, keymap};
use crate::text::shortened;
use crate::theme::{size, text};

/// The items of a menu, which say what they stand for.
pub struct Menu<E> {
    entries: Vec<Entry<E>>,
    /// Long enough for a field that finds one of those below its line.
    searchable: bool,
}

enum Entry<E> {
    Item(Item<E>),
    More(Item<Menu<E>>),
    Line,
}

/// An item: what it is called, and what it stands for.
pub struct Item<E> {
    text: String,
    icon: Option<IconName>,
    key: Option<Shortcut>,
    disabled: bool,
    danger: bool,
    /// Of several: whether it is the one in use.
    checked: Option<bool>,
    chosen: E,
}

impl<E> Item<E> {
    fn new(text: impl Into<String>, chosen: E) -> Item<E> {
        Item {
            text: text.into(),
            icon: None,
            key: None,
            disabled: false,
            danger: false,
            checked: None,
            chosen,
        }
    }

    pub fn icon(&mut self, icon: IconName) -> &mut Self {
        self.icon = Some(icon);
        self
    }

    /// What does the same from the keyboard.
    pub fn key(&mut self, command: Command) -> &mut Self {
        self.key = keymap().keys(command).next();
        self
    }

    /// Greyed unless it is `ready`: it keeps its place.
    pub fn when(&mut self, ready: bool) -> &mut Self {
        self.disabled = !ready;
        self
    }

    pub fn danger(&mut self) -> &mut Self {
        self.danger = true;
        self
    }

    pub fn checked(&mut self, checked: bool) -> &mut Self {
        self.checked = Some(checked);
        self
    }

    fn draw<'u, 'a>(&self, ui: &'u mut Ui<'a>) -> Element<'u, 'a, MenuItem> {
        let mut item = ui.menu_item(shortened(&self.text, text::MENU_LETTERS)).disabled(self.disabled);
        if let Some(icon) = self.icon {
            item = item.icon(icon);
        }
        if let Some(key) = self.key {
            item = item.shortcut(key);
        }
        if let Some(checked) = self.checked {
            item = item.checked(checked);
        }
        if self.danger { item.danger() } else { item }
    }

    fn map<F>(self, to: impl FnOnce(E) -> F) -> Item<F> {
        let Item { text, icon, key, disabled, danger, checked, chosen } = self;
        Item { text, icon, key, disabled, danger, checked, chosen: to(chosen) }
    }
}

impl<E> Default for Menu<E> {
    fn default() -> Self {
        Menu { entries: Vec::new(), searchable: false }
    }
}

impl<E> Menu<E> {
    /// Adds an item that stands for `chosen`.
    pub fn item(&mut self, text: impl Into<String>, chosen: E) -> &mut Item<E> {
        self.entries.push(Entry::Item(Item::new(text, chosen)));
        match self.entries.last_mut() {
            Some(Entry::Item(item)) => item,
            _ => unreachable!("it was pushed just now"),
        }
    }

    /// Adds an item that opens `menu`.
    pub fn more(&mut self, text: impl Into<String>, menu: Menu<E>) -> &mut Item<Menu<E>> {
        self.entries.push(Entry::More(Item::new(text, menu)));
        match self.entries.last_mut() {
            Some(Entry::More(item)) => item,
            _ => unreachable!("it was pushed just now"),
        }
    }

    /// Adds an item that stands for `chosen` below the first one.
    pub fn second(&mut self, text: &str, chosen: E) {
        self.entries.insert(self.entries.len().min(1), Entry::Item(Item::new(text, chosen)));
    }

    /// Adds an item that opens `menu` directly below the one that is called `above`.
    pub fn more_below(&mut self, above: &str, text: &str, menu: Menu<E>) -> Option<&mut Item<Menu<E>>> {
        let is_it = |entry: &Entry<E>| matches!(entry, Entry::More(item) if item.text == above);
        let at = self.entries.iter().position(is_it)? + 1;
        self.entries.insert(at, Entry::More(Item::new(text, menu)));
        match &mut self.entries[at] {
            Entry::More(item) => Some(item),
            _ => None,
        }
    }

    /// Adds the items of `other` below its own.
    pub fn append(&mut self, other: Menu<E>) {
        self.entries.extend(other.entries);
    }

    /// Begins another group.
    pub fn line(&mut self) {
        if !matches!(self.entries.last(), None | Some(Entry::Line)) {
            self.entries.push(Entry::Line);
        }
    }

    /// The same items that stand for something else.
    pub fn map<F>(self, to: &impl Fn(E) -> F) -> Menu<F> {
        let entry = |entry| match entry {
            Entry::Item(item) => Entry::Item(item.map(to)),
            Entry::More(item) => Entry::More(item.map(|menu| menu.map(to))),
            Entry::Line => Entry::Line,
        };
        Menu { entries: self.entries.into_iter().map(entry).collect(), searchable: self.searchable }
    }

    /// Leaves out what does not have the words that are typed, once there is a field for them.
    /// Returns what is typed there; `None` if there is no field.
    fn search(&mut self, ui: &mut Ui<'_>) -> Option<String> {
        if !self.searchable {
            return None;
        }
        let mut typed = ui.local("typed", String::new);
        let field = ui.text_input(&mut typed).placeholder("Find…").aria_label("Find");
        let field = field.w(size::MENU_FIELD).response();
        ui.focus_on_open(&field);
        let words = typed.trim().to_lowercase();
        ui.local_mut("typed", String::new, |kept| *kept = typed);
        let line = self.entries.iter().position(|entry| matches!(entry, Entry::Line)).unwrap_or(0);
        let mut place = 0..;
        self.entries.retain(|entry| {
            let above = place.next().is_some_and(|place| place <= line);
            above || matches!(entry, Entry::Item(item) if item.text.to_lowercase().contains(&words))
        });
        Some(words)
    }

    /// Draws the items in a menu of CPUI. Returns what the chosen one stands for.
    pub fn draw(mut self, ui: &mut Ui<'_>) -> Option<E> {
        self.search(ui);
        let mut chosen = None;
        for entry in self.entries {
            match entry {
                Entry::Item(item) => {
                    if item.draw(ui).clicked() {
                        chosen = Some(item.chosen);
                    }
                }
                Entry::More(item) => {
                    let more = ui.submenu(&item.text).disabled(item.disabled);
                    let more = if let Some(icon) = item.icon { more.icon(icon) } else { more };
                    chosen = more.children(|ui| item.chosen.draw(ui)).flatten().or(chosen);
                }
                Entry::Line => ui.menu_separator(),
            }
        }
        chosen
    }

    /// The items as text: `-` for a line, `(…)` around what is greyed, and what opens with its items.
    #[cfg(test)]
    pub fn outline(&self) -> String {
        let name = |text: &str, disabled| if disabled { format!("({text})") } else { text.to_owned() };
        let entry = |entry: &Entry<E>| match entry {
            Entry::Item(item) => name(&item.text, item.disabled),
            Entry::More(item) => {
                format!("{} > [{}]", name(&item.text, item.disabled), item.chosen.outline())
            }
            Entry::Line => "-".to_owned(),
        };
        self.entries.iter().map(entry).collect::<Vec<_>>().join(", ")
    }
}
