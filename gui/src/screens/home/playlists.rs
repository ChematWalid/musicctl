//! Playlists on Home, and those for each day.

use cpui::{Date, Ui};

use super::asked::Asked;
use super::sections::{Done, Drawer};
use crate::components::daily_row::today_card;
use crate::components::playlist_card::PlaylistCard;
use crate::components::shelf::Shelf;
use crate::state::covers::Art;
use crate::state::daily::Today;
use crate::state::library::{Playlist, Source};
use crate::state::shared::Shared;
use crate::theme::{size, track_row};

impl Drawer<'_> {
    /// Today's playlist large, or how to get one; the others small.
    ///
    /// It is as high as what is said there, also while that is not known.
    pub fn days(&mut self, ui: &mut Ui<'_>, shelf: &Shelf<'_>, playlists: &[Playlist]) -> Done {
        let there = playlists.first().is_some_and(|playlist| playlist.is_of(Date::today()));
        let shelf = Shelf { more: shelf.more.filter(|_| !playlists.is_empty()), ..*shelf };
        let (daily, quiet) = (self.daily, self.continues);
        let offer = daily.today(self.shared).filter(|today| !there && !matches!(today, Today::Ready(_)));
        self.playlists(ui, &shelf, playlists, |ui| {
            if there {
                return None;
            }
            let height = track_row(&ui.theme());
            ui.column()
                .w_fill()
                .min_h(height)
                .children(|ui| today_card(ui, &offer?, None, (&Art::None, None), quiet).map(Asked::Daily))
        })
    }

    pub fn playlists(
        &mut self,
        ui: &mut Ui<'_>,
        shelf: &Shelf<'_>,
        playlists: &[Playlist],
        above: impl FnOnce(&mut Ui<'_>) -> Option<Asked>,
    ) -> Done {
        let (player, today) = (self.player, Date::today());
        let Shared { covers, editing, .. } = &mut *self.shared;
        let (mut asked, mut offered) = (None, None);
        let went = shelf.show(
            ui,
            playlists.len(),
            |_| {},
            |ui| offered = above(ui),
            |ui, i, tab_stop| {
                let playlist = &playlists[i];
                let art = covers.mosaic(ui, playlist.front.iter().map(String::as_str), size::COVER_CARD);
                let wide = playlist.is_of(today);
                let card = PlaylistCard {
                    playing: player.plays(&Source::Playlist(playlist.name.clone())),
                    width: if wide { 2.0 * size::CARD } else { size::CARD },
                    wide,
                    locked: *editing,
                    art: art.as_deref(),
                    tab_stop,
                    ..PlaylistCard::of(playlist, today)
                };
                let used = ui.key(&playlist.name, |ui| card.show(ui));
                if let Some(event) = used.event {
                    asked = Some(Asked::Playlist(playlist.name.clone(), event));
                }
                used.area
            },
        );
        (asked.or(offered), went)
    }
}
