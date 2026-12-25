//! The change that runs now, and how somebody calls it off.

use cpui::Ui;

use super::envelope::Envelope;
use super::message::message;
use super::model::Model;
use super::shared::Shared;

#[derive(Default)]
pub struct Changing {
    count: u64,
    /// The name of the request, as musicctl knows it.
    running: Option<String>,
    called_off: bool,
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
        match (&self.running, self.called_off) {
            (None, _) => CallOff::Impossible,
            (Some(_), false) => CallOff::Possible,
            (Some(_), true) => CallOff::Asked,
        }
    }

    fn begin(&mut self) -> String {
        self.count += 1;
        let name = format!("gui-{}-{}", std::process::id(), self.count);
        (self.running, self.called_off) = (Some(name.clone()), false);
        name
    }

    /// Whether somebody wanted to call off the change `name`, which has ended.
    fn end(&mut self, name: &str) -> bool {
        self.running.take_if(|running| running == name).is_some() && std::mem::take(&mut self.called_off)
    }
}

impl Shared {
    /// Runs a command that changes something. `then` gets its result, unless it was called off in time.
    pub(super) fn change(
        &mut self,
        ui: &Ui<'_>,
        args: Vec<String>,
        then: impl FnOnce(&mut Model, &mut Ui<'_>, Result<Envelope, String>) + Send + 'static,
    ) {
        self.editing = true;
        let name = self.changing.begin();
        let request = name.clone();
        self.call(
            ui,
            move |client| client.change(&args, &request),
            move |model, ui, result| {
                let shared = &mut model.shared;
                shared.editing = false;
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

    /// Asks musicctl to leave the change that runs. The answer to the change itself says what became of it.
    pub fn call_off_change(&mut self, ui: &Ui<'_>) {
        let Some(name) = self.changing.running.clone() else { return };
        self.changing.called_off = true;
        self.call(
            ui,
            move |client| client.cancel_change(&name),
            |model, _, result| {
                if let Err(error) = result {
                    model.shared.error = Some(error.into());
                }
            },
        );
    }
}
