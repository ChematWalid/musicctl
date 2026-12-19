//! What plays now, and the bar that controls it.

use std::time::Duration;

use cpui::{IconName, Ui};

use crate::app::{Command, Page};
use crate::args;
use crate::client::{Playback, State};
use crate::library::clock;
use crate::shared::Shared;

/// Height of the bar.
pub const BAR: f32 = 60.0;

#[derive(Default)]
pub struct Player {
    pub now: Playback,
    /// When `now` was true.
    at: Duration,
    /// Where the user drags a slider to.
    seek: Option<f64>,
    volume: Option<f64>,
}

impl Player {
    pub fn update(&mut self, ui: &Ui<'_>, now: Playback) {
        (self.now, self.at) = (now, ui.elapsed());
    }

    /// Seconds into the track. The player reports only jumps, so the rest is counted here.
    pub fn position(&self, ui: &Ui<'_>) -> Option<f64> {
        let passed = match self.now.state {
            State::Playing => ui.elapsed().saturating_sub(self.at).as_secs_f64(),
            _ => 0.0,
        };
        let position = self.now.position? + passed;
        Some(position.min(self.now.duration.unwrap_or(f64::INFINITY)))
    }

    pub fn toggle(&self, ui: &Ui<'_>, shared: &mut Shared) {
        if self.now.player.is_some() {
            shared.control(ui, args!["toggle"]);
        }
    }

    pub fn bar(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, page: &mut Page) {
        let idle = self.now.player.is_none();
        let playing = self.now.state == State::Playing;
        let narrow = ui.window_size().0 < 1000.0;
        ui.row().w_fill().h(BAR).px(16).gap(12).items_center().bg_surface().children(|ui| {
            ui.row().gap(4).disabled(idle).children(|ui| {
                let button = |ui: &mut Ui<'_>, icon, name, action: &str, shared: &mut Shared| {
                    if ui.button(name).icon(icon).icon_only().ghost().tooltip(name).clicked() {
                        shared.control(ui, args![action]);
                    }
                };
                button(ui, IconName::SkipBack, "Previous", "previous", shared);
                let (icon, name) =
                    if playing { (IconName::Pause, "Pause") } else { (IconName::Play, "Resume") };
                if ui
                    .button(name)
                    .icon(icon)
                    .icon_only()
                    .primary()
                    .tooltip(format_args!("{name} (Ctrl+P)"))
                    .clicked()
                {
                    self.toggle(ui, shared);
                }
                button(ui, IconName::SkipForward, "Next", "next", shared);
                button(ui, IconName::Stop, "Stop", "stop", shared);
            });
            ui.column().w(if narrow { 150 } else { 240 }).children(|ui| {
                if idle {
                    ui.text("Nothing is playing").muted();
                    return;
                }
                let title = self.now.title.as_deref().or(self.now.player.as_deref()).unwrap_or_default();
                // Not as wide as the column: an Arabic title would go to its far side.
                ui.text(title).truncate();
                ui.text(self.now.artist.as_deref().unwrap_or_default()).muted().text_sm().truncate();
            });
            self.position_slider(ui, shared);
            self.volume_slider(ui, shared, narrow);
            let lyrics = ui.button("Lyrics").icon(IconName::Mic).ghost().tooltip("Lyrics of this track");
            if if narrow { lyrics.icon_only() } else { lyrics }.disabled(idle).clicked() {
                *page = Page::Playing;
            }
        });
        if playing {
            ui.request_repaint_after(Duration::from_millis(500));
        }
        if ui.action(Command::PlayPause) {
            self.toggle(ui, shared);
        }
    }

    fn position_slider(&mut self, ui: &mut Ui<'_>, shared: &mut Shared) {
        let position = self.position(ui);
        let duration = self.now.duration.filter(|&d| d > 0.0);
        let mut shown = self.seek.or(position).unwrap_or_default();
        let time = |known: Option<f64>| known.map_or("–:––".into(), clock);
        ui.text(time(position.map(|_| shown))).muted().text_sm().tabular_nums(true);
        let spoken = clock(shown);
        let slider = ui
            .slider(&mut shown, 0.0..=duration.unwrap_or(1.0))
            .step(1.0)
            .aria_label("Position")
            .aria_value(spoken)
            .w_fill()
            .disabled(position.is_none() || duration.is_none() || self.now.can_seek == Some(false))
            .response();
        ui.text(time(duration)).muted().text_sm().tabular_nums(true);
        if slider.changed() {
            self.seek = Some(shown);
        }
        // With the keyboard the value changes without a press.
        if self.seek.is_some() && !slider.pressed() {
            self.seek = None;
            self.now.position = Some(shown);
            self.at = ui.elapsed();
            shared.control(ui, args!["seek", format!("{shown:.0}")]);
        }
    }

    fn volume_slider(&mut self, ui: &mut Ui<'_>, shared: &mut Shared, narrow: bool) {
        let mut shown = self.volume.or(self.now.volume).unwrap_or(100.0);
        let icon = match shown {
            0.0 => IconName::VolumeOff,
            v if v < 50.0 => IconName::Volume,
            _ => IconName::VolumeHigh,
        };
        ui.icon(icon);
        let slider = ui
            .slider(&mut shown, 0.0..=100.0)
            .step(1.0)
            .aria_label("Volume")
            .w(if narrow { 60 } else { 100 })
            .disabled(self.now.volume.is_none())
            .response();
        if slider.changed() {
            self.volume = Some(shown);
        }
        if self.volume.is_some() && !slider.pressed() {
            self.volume = None;
            self.now.volume = Some(shown);
            shared.control(ui, args!["volume", format!("{shown:.0}")]);
        }
    }
}
