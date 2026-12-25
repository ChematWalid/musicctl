//! The server as a program: where it says it runs, its start and its end.

use std::ffi::OsString;
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Stdio};
use std::thread::sleep;
use std::time::{Duration, Instant};

use serde::Deserialize;

use super::Server;
use super::http::{Address, is_new_enough};
use crate::platform::programs::{command, command_apart};
use crate::state::envelope::Envelope;

/// A server that loads a large library for the first time reads every file.
const START_LIMIT: Duration = Duration::from_secs(300);
/// On exit, `serve` lets a running change finish for up to 30 s.
const STOP_LIMIT: Duration = Duration::from_secs(40);

/// The option that ends the server when this program is gone, however it ended: its stdin closes then.
const WITH_US: &str = "--with-stdin";
const TOO_OLD: &str = "This musicctl is too old for this GUI: update it.";

impl Server {
    fn musicctl(&self) -> Vec<OsString> {
        let mut line = vec![self.program.clone()];
        if let Some(config) = &self.config {
            line.extend(["--config".into(), config.clone()]);
        }
        line
    }

    /// The config file musicctl uses, and where its servers write their address.
    ///
    /// JSON is UTF-8 whatever the locale, also where the desktop starts programs without one.
    pub(super) fn config_path(&self) -> Result<(PathBuf, PathBuf), String> {
        #[derive(Deserialize)]
        struct Paths {
            path: PathBuf,
            state_dir: PathBuf,
        }
        let line = self.musicctl();
        let output = command(&line[0])
            .args(&line[1..])
            .args(["--json", "config", "path"])
            .env("PYTHONUTF8", "1")
            .stdin(Stdio::null())
            .output()
            .map_err(|e| format!("Cannot run {}: {e}", self.program.to_string_lossy()))?;
        let envelope: Envelope = serde_json::from_slice(&output.stdout).map_err(|e| {
            let stderr = String::from_utf8_lossy(&output.stderr);
            last_line(&stderr).unwrap_or_else(|| format!("Unexpected answer from musicctl: {e}"))
        })?;
        let paths: Paths = envelope.data_or_problem()?;
        Ok((paths.path, paths.state_dir.join("serve.json")))
    }

    /// Starts a server, and waits until it says where it is.
    ///
    /// The log is read to the end, also after the start: a full pipe would block the server.
    pub(super) fn launch(&self, state_file: &Path) -> Result<(Address, (Child, ChildStdin)), String> {
        let before = read_state(state_file);
        let mut child = self.spawn().map_err(|e| format!("Cannot start the musicctl server: {e}"))?;
        let (Some(keeper), Some(stderr)) = (child.stdin.take(), child.stderr.take()) else {
            return Err("Cannot start the musicctl server: no pipes".into());
        };
        let log = std::thread::spawn(move || {
            let mut last = None;
            for line in BufReader::new(stderr).lines().map_while(Result::ok) {
                last = last_line(&line).or(last);
            }
            last
        });
        let started = Instant::now();
        loop {
            if let Some(address) = read_state(state_file).filter(|a| Some(a) != before.as_ref()) {
                let own = (child, keeper);
                if is_new_enough(&address) {
                    return Ok((address, own));
                }
                stop(own);
                return Err(TOO_OLD.into());
            }
            if child.try_wait().is_ok_and(|status| status.is_some()) {
                drop(keeper);
                let why = log.join().ok().flatten().unwrap_or_default();
                if why.ends_with(&format!("unrecognized arguments: {WITH_US}")) {
                    return Err(TOO_OLD.into());
                }
                return Err(format!("The musicctl server does not start: {why}"));
            }
            if self.is_closing() || started.elapsed() > START_LIMIT {
                stop((child, keeper));
                return Err("The musicctl server does not start: it takes too long.".into());
            }
            sleep(Duration::from_millis(50));
        }
    }

    /// Nobody waits for it or reads what it says: it is there when this program has ended.
    pub(super) fn spawn_apart(&self, args: &[String]) -> Result<(), String> {
        let line = self.musicctl();
        let started = command_apart(&line[0])
            .args(&line[1..])
            .args(args)
            .env("PYTHONUTF8", "1")
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn();
        started.map(drop).map_err(|e| format!("Cannot run {}: {e}", self.program.to_string_lossy()))
    }

    /// Ctrl+C in a terminal is for the window, which then ends the server.
    fn spawn(&self) -> std::io::Result<Child> {
        let line = self.musicctl();
        command_apart(&line[0])
            .args(&line[1..])
            .args(["serve", "--port", "0", WITH_US])
            .env("PYTHONUTF8", "1")
            .stdin(Stdio::piped())
            .stdout(Stdio::null())
            .stderr(Stdio::piped())
            .spawn()
    }
}

pub fn read_state(path: &Path) -> Option<Address> {
    serde_json::from_slice(&std::fs::read(path).ok()?).ok()
}

/// Asks our server to end, and waits for it.
pub fn stop((mut server, keeper): (Child, ChildStdin)) {
    drop(keeper);
    let asked = Instant::now();
    while asked.elapsed() < STOP_LIMIT {
        if !matches!(server.try_wait(), Ok(None)) {
            return;
        }
        sleep(Duration::from_millis(20));
    }
    eprintln!("musicctl-gui: the musicctl server did not end; killing it");
    let _ = server.kill();
    let _ = server.wait();
}

fn last_line(text: &str) -> Option<String> {
    let line = text.lines().rfind(|line| !line.trim().is_empty())?;
    Some(line.trim().trim_start_matches("ERROR: ").to_owned())
}
