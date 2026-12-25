//! The changes that run now, and how somebody calls them off.

use cpui::Ui;

use super::envelope::Envelope;
use super::message::message;
use super::model::Model;
use super::shared::Shared;

#[derive(Default)]
pub struct Changing {
    count: u64,
    /// The names of the requests, as musicctl knows them, and whether each was called off.
    running: Vec<(String, bool)>,
    /// How many changes run, also those that cannot be called off.
    all: usize,
    /// How many of them are about the themes.
    pub(super) themes: usize,
}

/// What can be done about a change that takes long.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CallOff {
    /// Nothing is changed yet: something is only read for it.
    Impossible,
    Possible,
    /// musicctl was asked, and has not answered yet.
    Asked,
}

impl Changing {
    pub fn call_off(&self) -> CallOff {
        match self.running.as_slice() {
            [] => CallOff::Impossible,
            all if all.iter().all(|(_, called_off)| *called_off) => CallOff::Asked,
            _ => CallOff::Possible,
        }
    }

    fn begin(&mut self) -> String {
        self.count += 1;
        let name = format!("gui-{}-{}", std::process::id(), self.count);
        self.running.push((name.clone(), false));
        name
    }

    /// The change `name` could not be called off.
    fn go_on(&mut self, name: &str) {
        self.running.iter_mut().filter(|(running, _)| running == name).for_each(|(_, called_off)| {
            *called_off = false;
        });
    }

    /// Whether somebody wanted to call off the change `name`, which has ended.
    fn end(&mut self, name: &str) -> bool {
        let ended = self.running.iter().position(|(running, _)| running == name);
        ended.is_some_and(|i| self.running.swap_remove(i).1)
    }
}

impl Shared {
    /// Something is changed from now on, until [`release`](Self::release). Others may run at the same time.
    pub(super) fn hold(&mut self) {
        self.changing.all += 1;
        self.editing = true;
    }

    pub(super) fn release(&mut self) {
        self.changing.all -= 1;
        self.editing = self.changing.all > 0;
    }

    /// Runs a command that changes something. `then` gets its result, unless it was called off in time.
    pub(super) fn change(
        &mut self,
        ui: &Ui<'_>,
        args: Vec<String>,
        then: impl FnOnce(&mut Model, &mut Ui<'_>, Result<Envelope, String>) + Send + 'static,
    ) {
        self.hold();
        let name = self.changing.begin();
        let request = name.clone();
        self.call(
            ui,
            move |client| client.change(&args, &request),
            move |model, ui, result| {
                let shared = &mut model.shared;
                shared.release();
                let wanted = shared.changing.end(&name);
                if result.as_ref().is_ok_and(Envelope::was_cancelled) {
                    shared.stale = true;
                    shared.options.reload();
                    message(ui, "Cancelled. Nothing was changed.");
                    return;
                }
                if wanted && result.as_ref().is_ok_and(|envelope| envelope.ok) {
                    message(ui, "It was too late to cancel: the whole change is made.");
                }
                then(model, ui, result);
            },
        );
    }

    /// Asks musicctl to leave what is changed now. The answer to each change itself says what became of it.
    pub fn call_off_change(&mut self, ui: &Ui<'_>) {
        let running = self.changing.running.iter_mut().filter(|(_, called_off)| !called_off);
        let names: Vec<_> = running
            .map(|(name, called_off)| {
                *called_off = true;
                name.clone()
            })
            .collect();
        for name in names {
            let request = name.clone();
            self.call(
                ui,
                move |client| client.cancel_change(&request),
                move |model, _, result| {
                    if let Err(error) = result {
                        model.shared.changing.go_on(&name);
                        model.shared.error = Some(error.into());
                    }
                },
            );
        }
    }
}
