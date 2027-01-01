//! The sidebar, and where it and the keys lead.

use cpui::{Color, Font, Motion, Side, Ui};

use super::Gui;
use super::dragging::Door;
use super::layout::sidebar_form;
use crate::components::own_keys::take_keys;
use crate::components::sidebar::{
    Badge, NavEvent, Now, NowEvent, SidebarEvent, SidebarForm, SidebarProps, edge, sidebar,
};
use crate::nav::{Command, NAV, Page};
use crate::state::asked::{SongAction, Wish};
use crate::state::client::State;
use crate::state::library::Source;
use crate::state::model::Model;
use crate::state::push::AFTER;
use crate::state::shared::Shared;
use crate::state::sidebar::SidebarState;
use crate::state::tabs::UpkeepTab;
use crate::theme::{self, motion, size, space};

/// The sidebar over the page of a narrow window.
pub(super) const OVER: &str = "sidebar";

/// What of Settings these show.
const IN_SETTINGS: [(Command, &str); 4] = [
    (Command::Accounts, "logins"),
    (Command::Days, "recommend.daily_days"),
    (Command::Songs, "add_songs"),
    (Command::Taste, "recommend.genres"),
];

/// As wide as the user made it, or as the names of the pages need with the text size and the font.
fn sidebar_width(ui: &Ui<'_>, wish: &SidebarState) -> f32 {
    if wish.width != size::SIDEBAR {
        return wish.width;
    }
    let (font, items) = (Font::ui(ui.theme().font_size), NAV.iter().flat_map(|group| group.items));
    let names = items.map(|item| ui.font_system().measure(font, item.name)).fold(0.0, f32::max);
    (names + size::NAV_AROUND).clamp(size::SIDEBAR, size::SIDEBAR_MAX)
}

impl Gui {
    /// The sidebar, beside the page or over it. Returns how much room it takes from the page.
    pub(super) fn sidebar(&mut self, ui: &mut Ui<'_>) -> f32 {
        self.note_playlists(ui);
        let state = &self.window.state.sidebar;
        let (window, wide) = (ui.window_size().0, sidebar_width(ui, state));
        let peek = self.hold.peek;
        let rail = !peek && sidebar_form(window, state) == SidebarForm::Rail;
        let form = if rail { SidebarForm::Rail } else { SidebarForm::Full(wide) };
        self.hold_over_rail(ui, form);
        let open = if form == SidebarForm::Rail { 0.0 } else { 1.0 };
        let open = ui.animate_with("sidebar", open, Motion::new(motion::SIDEBAR).ease_out());
        let width = size::RAIL + (wide - size::RAIL) * open;
        let (mut event, mut dragged) = (None, None);
        ui.stack().w(width).h_fill().overflow_hidden().children(|ui| {
            let shelf = theme::shelf(&self.shared.look, &ui.theme());
            event = self.draw_sidebar(ui, form, (self.shared.top(), shelf));
            if window >= size::SIDEBAR_FROM {
                dragged = edge(ui, width);
            }
        });
        if let Some(to) = dragged {
            self.window.state.sidebar.resize(to);
        }
        if window >= size::SIDEBAR_FROM {
            ui.close_dialog(OVER);
        }
        let chosen = self.sidebar_over(ui, wide);
        if let Some(event) = chosen.or(event) {
            self.on_sidebar(ui, event);
        }
        width
    }

    /// The sidebar over the page, `wide` as it was. Returns what was chosen in it.
    ///
    /// What only opens a group leaves the sidebar there. When its button to close it was used, it is closed
    /// by now, so that is not passed on.
    fn sidebar_over(&mut self, ui: &mut Ui<'_>, wide: f32) -> Option<SidebarEvent> {
        let over = ui.sheet(OVER).title("Go to").side(Side::Left).size(wide + 2.0 * space::PAGE);
        let chosen = over
            .children(|ui| {
                take_keys();
                self.draw_sidebar(ui, SidebarForm::Full(wide), (0.0, ui.theme().surface))
            })
            .flatten();
        if chosen.as_ref().is_some_and(|event| !matches!(event, SidebarEvent::Nav(NavEvent::Toggle(_)))) {
            ui.close_dialog(OVER);
        }
        chosen.filter(|event| !matches!(event, SidebarEvent::Collapse))
    }

    /// Finds out which playlists were played last.
    fn note_playlists(&mut self, ui: &Ui<'_>) {
        let Model { shared, overview, window, .. } = &mut self.model;
        if shared.playlists.value.is_some() {
            overview.read_plays(ui, shared);
        }
        let known = shared.playlists.value.as_deref_mut().unwrap_or_default();
        overview.note_plays(known);
        window.state.sidebar.note_recent(known);
    }

    /// It begins so much lower, on this colour.
    fn draw_sidebar(
        &mut self,
        ui: &mut Ui<'_>,
        form: SidebarForm,
        (top, back): (f32, Color),
    ) -> Option<SidebarEvent> {
        let Model { shared, browse, page, player, window, overview, .. } = &mut self.model;
        let state = &window.state;
        let badge = Badge { running: shared.running(), failed: shared.failed_since(state.failures_seen) };
        let Shared { playlists, covers, editing, changing, patience, dragged, offline, jobs, .. } = shared;
        let slow = patience.is_over(ui, *editing).then(|| changing.call_off());
        let known = playlists.value.as_deref().unwrap_or_default();
        let plays = player.source();
        let playing = match &plays {
            Some(Source::Playlist(name)) => Some((name.as_str(), player.now.state == State::Playing)),
            _ => None,
        };
        let props = SidebarProps {
            form,
            top,
            back,
            page: *page,
            source: &browse.source,
            playlists: &state.sidebar.at_hand(known, playing.map(|(name, _)| name)),
            total: known.len(),
            playing,
            error: playlists.error.as_deref(),
            badge,
            now: Now::new(offline.as_deref(), jobs.all(), slow),
            open: &state.sidebar.open,
            locked: *editing,
            order: overview.look.order,
            dragged: dragged.as_ref(),
        };
        sidebar(ui, &props, |ui, playlist| covers.of_playlist(ui, playlist, size::COVER_SIDEBAR))
    }

    /// Makes the sidebar a rail or wide again; in a narrow window, opens it over the page.
    fn collapse(&mut self, ui: &mut Ui<'_>) {
        if ui.window_size().0 >= size::SIDEBAR_FROM {
            let state = &mut self.window.state.sidebar;
            state.collapsed = !state.collapsed;
        } else if ui.is_dialog_open(OVER) {
            ui.close_dialog(OVER);
        } else {
            ui.open_dialog(OVER);
        }
    }

    fn on_sidebar(&mut self, ui: &mut Ui<'_>, event: SidebarEvent) {
        match event {
            SidebarEvent::Collapse => self.collapse(ui),
            SidebarEvent::ReadAgain => self.shared.stale = true,
            SidebarEvent::Nav(NavEvent::Page(page)) => self.go(ui, page),
            SidebarEvent::Nav(NavEvent::Linger) => {
                self.hold.over = self.hold.over.or(Some(Door::Playlists));
            }
            SidebarEvent::Now(NowEvent::Show) => self.go(ui, Page::Activity),
            SidebarEvent::Now(NowEvent::Cancel(number)) => self.shared.cancel(ui, number),
            SidebarEvent::Now(NowEvent::CallOff) => self.shared.call_off_change(ui),
            SidebarEvent::Drop(target) => self.shared.drop_on(ui, SongAction::Add(target)),
            SidebarEvent::Nav(NavEvent::Toggle(group)) => self.window.state.sidebar.toggle(group),
            SidebarEvent::Open(name) => self.open(ui, Source::Playlist(name)),
            SidebarEvent::Playlist(name, event) => self.on_playlist(ui, &name, event),
            SidebarEvent::Playlists(event) => self.on_library(ui, event),
        }
    }

    /// Shows the page of an entry of [`NAV`].
    fn go(&mut self, ui: &Ui<'_>, page: Page) {
        match page {
            Page::Tracks => self.open(ui, Source::Library),
            page => self.page = page,
        }
    }

    /// Goes where keys and the buttons in the window lead.
    pub(super) fn follow_commands(&mut self, ui: &mut Ui<'_>) {
        if ui.action(Command::Sidebar) {
            self.collapse(ui);
        }
        for item in NAV.iter().flat_map(|group| group.items) {
            if item.key.is_some_and(|key| ui.action(key)) {
                self.go(ui, item.page);
            }
        }
        if ui.action(Command::Playing) {
            self.show_playing(ui, self.shared.here.tabs.beside);
        }
        if ui.action(Command::Activity) {
            self.page = Page::Activity;
        }
        if ui.action(Command::Search) {
            if self.page != Page::Tracks {
                self.open(ui, Source::Library);
            }
            self.tracks.focus_search = true;
        }
        self.follow_messages(ui);
    }

    /// Goes where the buttons of messages lead.
    fn follow_messages(&mut self, ui: &mut Ui<'_>) {
        self.follow_remedies(ui);
        self.follow_update_buttons(ui);
        for (command, item) in IN_SETTINGS {
            if ui.action(command) {
                self.model.show_setting(item);
            }
        }
        if ui.action(Command::Services) {
            self.page = Page::Services;
        }
        if ui.action(Command::AddSong) {
            self.model.wish = Some(Wish::Song(String::new()));
        }
        if ui.action(Command::Pushed) {
            ui.open_dialog(AFTER);
        }
        if ui.action(Command::Problems) {
            self.page = Page::Upkeep;
            self.shared.here.tabs.upkeep = UpkeepTab::Health;
            let Model { shared, upkeep, .. } = &mut self.model;
            shared.check_health(ui, &mut upkeep.health);
        }
        if ui.action(Command::OpenOffered)
            && let Some(name) = self.model.shared.offered.take()
        {
            self.model.open(ui, Source::Playlist(name));
        }
        if ui.action(Command::QueryWords) {
            self.page = Page::Query;
            self.model.query.result.clear();
        }
        if ui.action(Command::WriteLyrics) {
            self.model.write_offered_lyrics(ui);
        }
        if ui.action(Command::GoOnWithLyrics) {
            self.model.go_on_with_lyrics(ui);
        }
    }
}
