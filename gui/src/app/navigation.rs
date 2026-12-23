//! The sidebar, and where it and the keys lead.

use cpui::Ui;

use super::Gui;
use crate::components::sidebar::{Badge, NavEvent, SidebarEvent, SidebarProps, sidebar};
use crate::nav::{Command, NAV, Page};
use crate::state::client::State;
use crate::state::library::{Playlist, Source};
use crate::state::model::Model;
use crate::state::shared::Shared;
use crate::theme::size;

impl Gui {
    pub(super) fn sidebar(&mut self, ui: &mut Ui<'_>) {
        let Model { shared, browse, page, player, window, overview, .. } = &mut self.model;
        let state = &mut window.state;
        if shared.playlists.value.is_some() {
            overview.read_plays(ui, shared);
        }
        let badge = Badge { running: shared.running(), failed: shared.failed_since(state.failures_seen) };
        let Shared { playlists, covers, editing, .. } = shared;
        let known = playlists.value.as_deref_mut().unwrap_or_default();
        overview.note_plays(known);
        state.sidebar.note_recent(known);
        let plays = player.source();
        let playing = match &plays {
            Some(Source::Playlist(name)) => Some((name.as_str(), player.now.state == State::Playing)),
            _ => None,
        };
        let props = SidebarProps {
            page: *page,
            source: &browse.source,
            playlists: &state.sidebar.at_hand(known, playing.map(|(name, _)| name)),
            total: known.len(),
            playing,
            error: playlists.error.as_deref(),
            badge,
            open: &state.sidebar.open,
            locked: *editing,
        };
        let art =
            |ui: &Ui<'_>, playlist: &Playlist| covers.playlist(ui, &playlist.front, size::COVER_SIDEBAR);
        if let Some(event) = sidebar(ui, &props, art) {
            self.on_sidebar(ui, event);
        }
    }

    fn on_sidebar(&mut self, ui: &mut Ui<'_>, event: SidebarEvent) {
        let shared = &mut self.model.shared;
        match event {
            SidebarEvent::Nav(NavEvent::Page(page)) => self.go(ui, page),
            SidebarEvent::Nav(NavEvent::Toggle(group)) => self.window.state.sidebar.toggle(group),
            SidebarEvent::Open(name) => self.open(ui, Source::Playlist(name)),
            SidebarEvent::Playlist(name, event) => self.playlists.on_playlist(ui, shared, &name, event),
            SidebarEvent::Playlists(event) => self.playlists.on_library(ui, shared, event),
        }
    }

    /// Shows the page of an entry of [`NAV`].
    fn go(&mut self, ui: &Ui<'_>, page: Page) {
        match page {
            Page::Tracks => self.open(ui, Source::Library),
            page => self.page = page,
        }
    }

    /// Goes where keys and the buttons of messages lead.
    pub(super) fn follow_commands(&mut self, ui: &Ui<'_>) {
        for item in NAV.iter().flat_map(|group| group.items) {
            if item.key.is_some_and(|key| ui.action(key)) {
                self.go(ui, item.page);
            }
        }
        if ui.action(Command::Playing) {
            self.page = Page::Playing;
        }
        if ui.action(Command::Activity) {
            self.page = Page::Activity;
        }
        if ui.action(Command::Accounts) {
            self.page = Page::Settings;
            self.settings.show_accounts();
        }
        if ui.action(Command::Search) {
            self.page = Page::Tracks;
            self.tracks.focus_search = true;
        }
    }
}
