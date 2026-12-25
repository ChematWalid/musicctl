//! [`Client`] over `musicctl serve` (JSON-RPC and Server-Sent Events, see SPEC.md).
//!
//! It uses the server that already runs for the same config, else starts one of its own, which ends
//! with the window.

mod http;
mod process;
#[cfg(test)]
mod tests;

use std::ffi::OsString;
use std::io::BufRead;
use std::process::{Child, ChildStdin};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Mutex, MutexGuard, PoisonError};
use std::thread::sleep;
use std::time::{Duration, Instant};

use serde::Deserialize;
use serde_json::{Value, json};

use self::http::{Address, Lost, serves};
use self::process::{read_state, stop};
use super::client::{Client, Event, JobId, Started};
use super::envelope::{Envelope, read};

const RETRY: Duration = Duration::from_secs(5);

pub struct Server {
    program: OsString,
    config: Option<OsString>,
    link: Mutex<Link>,
    closing: AtomicBool,
    /// The player started from this window.
    /// shortcut: known by name only, so one that another program started later with `--background`
    /// (it replaces ours) is stopped too; needs `player stop` to accept an identity.
    player: Mutex<Option<String>>,
    /// The one that plays a preview over it.
    preview: Mutex<Option<String>>,
}

#[derive(Default)]
struct Link {
    address: Option<Address>,
    own: Option<(Child, ChildStdin)>,
}

impl Server {
    pub fn new(program: OsString, config: Option<OsString>) -> Server {
        Server {
            program,
            config,
            link: Mutex::default(),
            closing: AtomicBool::new(false),
            player: Mutex::default(),
            preview: Mutex::default(),
        }
    }

    /// Stops the player and the server that this program started.
    ///
    /// A start in progress holds the lock, and gives up when it sees that the window closes. The preview goes
    /// first: the player below it is found only then. The call fails when the player has ended by itself.
    pub fn close(&self) -> Result<(), String> {
        self.closing.store(true, Ordering::Relaxed);
        let link = std::mem::take(&mut *self.lock());
        let take =
            |player: &Mutex<Option<String>>| player.lock().unwrap_or_else(PoisonError::into_inner).take();
        let players = [take(&self.preview), take(&self.player)];
        let mut result = Ok(());
        for player in players.into_iter().flatten() {
            let Some(address) = &link.address else { break };
            let stop = json!({"args": ["player", "stop", "--player", player]});
            if matches!(address.call("command", &stop), Err(Lost::Unsent(_) | Lost::Unanswered(_))) {
                result = Err(format!("The music may go on in {player}: musicctl no longer answers."));
            }
        }
        if let Some(own) = link.own {
            stop(own);
        }
        result
    }

    fn lock(&self) -> MutexGuard<'_, Link> {
        self.link.lock().unwrap_or_else(PoisonError::into_inner)
    }

    fn is_closing(&self) -> bool {
        self.closing.load(Ordering::Relaxed)
    }

    fn address(&self) -> Result<Address, String> {
        let mut link = self.lock();
        if self.is_closing() {
            return Err("The GUI is closing.".into());
        }
        if let Some(address) = &link.address {
            return Ok(address.clone());
        }
        let (config, state_file) = self.config_path()?;
        let running = read_state(&state_file).filter(|address| serves(address, &config));
        let address = match running {
            Some(address) => address,
            None => {
                let (address, own) = self.launch(&state_file)?;
                link.own = Some(own);
                address
            }
        };
        link.address = Some(address.clone());
        Ok(address)
    }

    /// Looks for a server again at the next request.
    fn forget(&self, address: &Address) {
        let mut link = self.lock();
        if link.address.as_ref() == Some(address) {
            link.address = None;
            if let Some(own) = link.own.take() {
                stop(own);
            }
        }
    }

    fn call(&self, method: &str, params: &Value) -> Result<Value, String> {
        let mut again = true;
        loop {
            let address = self.address()?;
            match address.call(method, params) {
                Ok(result) => return result,
                Err(Lost::Unsent(why) | Lost::Unanswered(why)) if self.is_closing() => return Err(why),
                Err(Lost::Unsent(_)) if again => again = false,
                Err(Lost::Unsent(why)) => return Err(format!("musicctl does not answer: {why}")),
                Err(Lost::Unanswered(why)) => {
                    self.forget(&address);
                    return Err(format!(
                        "The musicctl server stopped before it answered ({why}). \
                         Check whether the change was made."
                    ));
                }
            }
            self.forget(&address);
        }
    }

    /// Reports events until the connection ends.
    fn follow(&self, report: &dyn Fn(Event)) -> Result<(), String> {
        let address = self.address()?;
        let lost = |lost: Lost| {
            self.forget(&address);
            match lost {
                Lost::Unsent(why) | Lost::Unanswered(why) => why,
            }
        };
        let (status, _, mut stream) = address.send("GET /events", None, None).map_err(lost)?;
        if status != 200 {
            return Err(lost(Lost::Unsent(format!("no events (HTTP {status})"))));
        }
        report(Event::Connected);
        let mut line = Vec::new();
        while stream.read_until(b'\n', &mut line).is_ok_and(|n| n > 0) {
            if let Some(data) = line.strip_prefix(b"data:") {
                match serde_json::from_slice(data) {
                    Ok(event) => report(event),
                    Err(e) => eprintln!("musicctl-gui: unreadable event: {e}"),
                }
            }
            line.clear();
        }
        Err(lost(Lost::Unanswered("the server stopped".into())))
    }
}

impl Client for Server {
    fn command(&self, args: &[String]) -> Result<Envelope, String> {
        read(self.call("command", &json!({"args": args}))?)
    }

    fn change(&self, args: &[String], request: &str) -> Result<Envelope, String> {
        read(self.call("command", &json!({"args": args, "request": request}))?)
    }

    fn cancel_change(&self, request: &str) -> Result<(), String> {
        self.call("cancel_request", &json!({"request": request})).map(drop)
    }

    fn start(&self, args: &[String], title: &str) -> Result<Started, String> {
        read(self.call("start", &json!({"args": args, "title": title}))?)
    }

    fn start_apart(&self, args: &[String]) -> Result<(), String> {
        self.spawn_apart(args)
    }

    fn cancel(&self, job: &JobId) -> Result<(), String> {
        self.call("cancel", &json!({"job": job})).map(drop)
    }

    fn secret(&self, key: &str, value: Option<&str>) -> Result<Value, String> {
        let params = match value {
            Some(value) => json!({"key": key, "value": value}),
            None => json!({"key": key, "clear": true}),
        };
        self.call("secret", &params)
    }

    fn phone_password(&self) -> Result<Value, String> {
        self.call("phone_password", &json!({}))
    }

    fn capabilities(&self) -> Result<Value, String> {
        self.call("capabilities", &json!({}))
    }

    fn ended(&self) -> Result<Vec<(JobId, Envelope)>, String> {
        #[derive(Deserialize)]
        struct Job {
            job: JobId,
            envelope: Option<Envelope>,
        }
        let jobs: Vec<Job> = read(self.call("jobs", &json!({}))?)?;
        Ok(jobs.into_iter().filter_map(|job| Some((job.job, job.envelope?))).collect())
    }

    fn own_player(&self, player: Option<&str>) {
        *self.player.lock().unwrap_or_else(PoisonError::into_inner) = player.map(str::to_owned);
    }

    /// Nobody waits for a server that is being started or stopped.
    fn ends_with_window(&self) -> bool {
        self.link.try_lock().is_ok_and(|link| link.own.is_some())
    }

    fn owned_player(&self) -> Option<String> {
        self.player.lock().unwrap_or_else(PoisonError::into_inner).clone()
    }

    fn own_preview(&self, player: Option<&str>) {
        *self.preview.lock().unwrap_or_else(PoisonError::into_inner) = player.map(str::to_owned);
    }

    /// The first attempt after a crash comes at once; a server that keeps crashing must not keep the computer
    /// busy.
    fn listen(&self, report: &dyn Fn(Event)) {
        while let Err(why) = self.follow(report) {
            if self.is_closing() {
                return;
            }
            report(Event::Lost(why));
            let wait = Instant::now();
            while wait.elapsed() < RETRY && !self.is_closing() {
                sleep(Duration::from_millis(100));
            }
        }
    }
}
