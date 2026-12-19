//! [`Client`] over `musicctl serve` (JSON-RPC and Server-Sent Events, see SPEC.md).
//!
//! It uses the server that already runs for the same config, else starts one of its own, which ends
//! with the window. The HTTP client is written here: it talks to one known local server, so a crate
//! (ureq brings nine) would add more code than it saves.

use std::ffi::OsString;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Mutex, MutexGuard, PoisonError};
use std::thread::sleep;
use std::time::{Duration, Instant};

use serde::Deserialize;
use serde_json::{Value, json};

use crate::args;
use crate::client::{Client, Envelope, Event, JobId, read};

/// A server that loads a large library for the first time reads every file.
const START_LIMIT: Duration = Duration::from_secs(300);
/// On exit, `serve` lets a running change finish for up to 30 s.
const STOP_LIMIT: Duration = Duration::from_secs(40);
const RETRY: Duration = Duration::from_secs(5);

/// Ends the server when this program is gone, however it ended: `cat` sees its stdin close. The
/// server replaces the shell, so it is our direct child.
const KEEPER: &str = r#"exec 3<&0; { cat <&3; kill $$; } >/dev/null 2>&1 & exec "$@" 3<&- </dev/null"#;

pub struct Server {
    program: OsString,
    config: Option<OsString>,
    link: Mutex<Link>,
    closing: AtomicBool,
    /// The player started from this window.
    /// shortcut: known by name only, so one that another program started later with `--background`
    /// (it replaces ours) is stopped too; needs `player stop` to accept an identity.
    player: Mutex<Option<String>>,
}

#[derive(Default)]
struct Link {
    address: Option<Address>,
    own: Option<(Child, ChildStdin)>,
}

/// `serve.json`.
#[derive(Clone, Debug, PartialEq, Deserialize)]
struct Address {
    url: String,
    token: String,
}

/// Why a request got no answer.
enum Lost {
    /// It never reached the server, so it can be sent again.
    Unsent(String),
    Unanswered(String),
}

impl Server {
    pub fn new(program: OsString, config: Option<OsString>) -> Server {
        Server {
            program,
            config,
            link: Mutex::default(),
            closing: AtomicBool::new(false),
            player: Mutex::default(),
        }
    }

    /// Stops the player and the server that this program started.
    pub fn close(&self) -> Result<(), String> {
        // A start in progress holds the lock, and gives up when it sees this.
        self.closing.store(true, Ordering::Relaxed);
        let link = std::mem::take(&mut *self.lock());
        let player = self.player.lock().unwrap_or_else(PoisonError::into_inner).take();
        let mut result = Ok(());
        if let (Some(player), Some(address)) = (player, &link.address) {
            let stop = json!({"args": ["player", "stop", "--player", player]});
            // It fails when the player has ended by itself.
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
            return Err("The window is closing.".into());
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

    fn musicctl(&self) -> Vec<OsString> {
        let mut line = vec![self.program.clone()];
        if let Some(config) = &self.config {
            line.extend(["--config".into(), config.clone()]);
        }
        line
    }

    /// The config file musicctl uses, and where its servers write their address.
    fn config_path(&self) -> Result<(PathBuf, PathBuf), String> {
        #[derive(Deserialize)]
        struct Paths {
            path: PathBuf,
            state_dir: PathBuf,
        }
        let line = self.musicctl();
        let output = Command::new(&line[0])
            .args(&line[1..])
            .args(["--json", "config", "path"])
            // JSON is UTF-8 whatever the locale, also where the desktop starts programs without one.
            .env("PYTHONUTF8", "1")
            .stdin(Stdio::null())
            .output()
            .map_err(|e| format!("Cannot run {}: {e}", self.program.to_string_lossy()))?;
        let envelope: Envelope = serde_json::from_slice(&output.stdout).map_err(|e| {
            let stderr = String::from_utf8_lossy(&output.stderr);
            last_line(&stderr).unwrap_or_else(|| format!("Unexpected answer from musicctl: {e}"))
        })?;
        let paths: Paths = envelope.data()?;
        Ok((paths.path, paths.state_dir.join("serve.json")))
    }

    fn launch(&self, state_file: &Path) -> Result<(Address, (Child, ChildStdin)), String> {
        let before = read_state(state_file);
        let mut child = Command::new("/bin/sh")
            .args(["-c", KEEPER, "sh"])
            .args(self.musicctl())
            .args(["serve", "--port", "0"])
            .env("PYTHONUTF8", "1")
            // Ctrl+C in a terminal is for the window, which then ends the server.
            .process_group(0)
            .stdin(Stdio::piped())
            .stdout(Stdio::null())
            .stderr(Stdio::piped())
            .spawn()
            .map_err(|e| format!("Cannot start the musicctl server: {e}"))?;
        let (Some(keeper), Some(stderr)) = (child.stdin.take(), child.stderr.take()) else {
            return Err("Cannot start the musicctl server: no pipes".into());
        };
        // Read to the end, also after the start: a full pipe would block the server.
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
                if has_jobs(&address) {
                    return Ok((address, own));
                }
                stop(own);
                return Err("This musicctl is too old for this window: update it.".into());
            }
            if child.try_wait().is_ok_and(|status| status.is_some()) {
                drop(keeper);
                let why = log.join().ok().flatten().unwrap_or_default();
                return Err(format!("The musicctl server does not start: {why}"));
            }
            if self.is_closing() || started.elapsed() > START_LIMIT {
                stop((child, keeper));
                return Err("The musicctl server does not start: it takes too long.".into());
            }
            sleep(Duration::from_millis(50));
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

    fn start(&self, args: &[String]) -> Result<JobId, String> {
        Ok(self.call("start", &json!({"args": args}))?["job"].take())
    }

    fn cancel(&self, job: &JobId) -> Result<(), String> {
        self.call("cancel", &json!({"job": job})).map(drop)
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

    fn own_player(&self, player: &str) {
        *self.player.lock().unwrap_or_else(PoisonError::into_inner) = Some(player.to_owned());
    }

    fn listen(&self, report: &dyn Fn(Event)) {
        while let Err(why) = self.follow(report) {
            if self.is_closing() {
                return;
            }
            report(Event::Lost(why));
            // The first attempt after a crash comes at once; a server that keeps crashing must not
            // keep the computer busy.
            let wait = Instant::now();
            while wait.elapsed() < RETRY && !self.is_closing() {
                sleep(Duration::from_millis(100));
            }
        }
    }
}

impl Address {
    /// Sends a request; returns the status, the length of the body and its start.
    fn send(
        &self,
        request: &str,
        body: Option<&str>,
        timeout: Option<Duration>,
    ) -> Result<(u16, u64, BufReader<TcpStream>), Lost> {
        let unsent = |e: &dyn std::fmt::Display| Lost::Unsent(e.to_string());
        let host = self.url.trim_start_matches("http://").trim_end_matches('/');
        let mut addresses = host.to_socket_addrs().map_err(|e| unsent(&e))?;
        let address = addresses.next().ok_or_else(|| unsent(&"no address"))?;
        let mut stream =
            TcpStream::connect_timeout(&address, Duration::from_secs(5)).map_err(|e| unsent(&e))?;
        stream.set_read_timeout(timeout).map_err(|e| unsent(&e))?;
        let body = body.unwrap_or_default();
        let message = format!(
            "{request} HTTP/1.1\r\nHost: {host}\r\nAuthorization: Bearer {}\r\n\
             Content-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
            self.token,
            body.len()
        );
        let unanswered = |e: std::io::Error| Lost::Unanswered(e.to_string());
        stream.write_all(message.as_bytes()).map_err(unanswered)?;
        let mut answer = BufReader::new(stream);
        let mut line = String::new();
        answer.read_line(&mut line).map_err(unanswered)?;
        let status = line.split(' ').nth(1).and_then(|status| status.parse().ok());
        let status = status.ok_or_else(|| Lost::Unanswered("the connection closed".into()))?;
        let mut length = u64::MAX; // until the connection closes
        loop {
            line.clear();
            answer.read_line(&mut line).map_err(unanswered)?;
            match line.trim_end().split_once(':') {
                Some((name, value)) if name.eq_ignore_ascii_case("content-length") => {
                    length = value.trim().parse().unwrap_or(length);
                }
                Some(_) => {}
                None => return Ok((status, length, answer)),
            }
        }
    }

    /// Calls a JSON-RPC method. The inner error is the server's refusal.
    fn call(&self, method: &str, params: &Value) -> Result<Result<Value, String>, Lost> {
        self.call_within(method, params, None)
    }

    fn call_within(
        &self,
        method: &str,
        params: &Value,
        timeout: Option<Duration>,
    ) -> Result<Result<Value, String>, Lost> {
        let request = json!({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).to_string();
        let (status, length, answer) = self.send("POST /", Some(&request), timeout)?;
        // Another server took over this port: this one has ended.
        if status == 401 {
            return Err(Lost::Unsent("its token changed".into()));
        }
        let mut body = Vec::new();
        answer.take(length).read_to_end(&mut body).map_err(|e| Lost::Unanswered(e.to_string()))?;
        if length != u64::MAX && (body.len() as u64) < length {
            return Err(Lost::Unanswered("the connection closed".into()));
        }
        let Ok(mut answer) = serde_json::from_slice::<Value>(&body) else {
            return Ok(Err(format!("Unexpected answer from musicctl (HTTP {status})")));
        };
        for error in [&answer["error"]["message"], &answer["error"]] {
            if let Some(message) = error.as_str() {
                return Ok(Err(message.to_owned()));
            }
        }
        Ok(Ok(answer["result"].take()))
    }
}

/// Whether the server at `address` runs, uses `config` and makes real changes.
fn serves(address: &Address, config: &Path) -> bool {
    let question = json!({"args": args!["config", "path"]});
    let answer = address.call_within("command", &question, Some(Duration::from_secs(5)));
    let envelope = answer.ok().and_then(Result::ok).and_then(|value| read::<Envelope>(value).ok());
    envelope.is_some_and(|e| !e.meta.dry_run && e.data["path"].as_str().map(Path::new) == Some(config))
        && has_jobs(address)
}

fn has_jobs(address: &Address) -> bool {
    matches!(address.call("capabilities", &json!({})), Ok(Ok(it)) if !it["methods"]["start"].is_null())
}

fn read_state(path: &Path) -> Option<Address> {
    serde_json::from_slice(&std::fs::read(path).ok()?).ok()
}

/// Asks our server to end, and waits for it.
fn stop((mut server, keeper): (Child, ChildStdin)) {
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

#[cfg(test)]
mod tests {
    use std::net::TcpListener;
    use std::os::unix::fs::PermissionsExt;
    use std::sync::Arc;

    use super::*;

    /// A `musicctl` whose server is played by this test; it only says where that is, and waits.
    struct Fake {
        dir: PathBuf,
        listener: Arc<TcpListener>,
    }

    impl Fake {
        fn new(name: &str) -> Fake {
            let dir = std::env::temp_dir().join(format!("musicctl-gui-test-{}-{name}", std::process::id()));
            std::fs::create_dir_all(&dir).unwrap();
            let listener = TcpListener::bind("127.0.0.1:0").unwrap();
            let path = dir.display();
            let script = format!(
                r#"#!/bin/sh
case "$*" in
*path) echo '{{"ok": true, "data": {{"path": "{path}/config.toml", "state_dir": "{path}"}}, "meta": {{}}}}' ;;
*) echo $$ >> "{path}/pids"
   echo "{{\"url\": \"http://{}\", \"token\": \"$$\"}}" > "{path}/serve.json"
   trap 'rm "{path}/serve.json"; exit' TERM; while :; do sleep 0.05; done ;;
esac
"#,
                listener.local_addr().unwrap()
            );
            let program = dir.join("musicctl");
            std::fs::write(&program, script).unwrap();
            std::fs::set_permissions(&program, std::fs::Permissions::from_mode(0o755)).unwrap();
            Fake { dir, listener: Arc::new(listener) }
        }

        fn server(&self) -> Server {
            Server::new(self.dir.join("musicctl").into(), None)
        }

        /// Answers requests with what `answer` makes of them; nothing closes the connection.
        fn answer(&self, answer: impl Fn(&str) -> Option<String> + Send + 'static) {
            let listener = self.listener.clone();
            std::thread::spawn(move || {
                for stream in listener.incoming() {
                    let mut stream = BufReader::new(stream.unwrap());
                    let (mut head, mut length) = (String::new(), 0);
                    while !head.ends_with("\r\n\r\n") && stream.read_line(&mut head).unwrap() > 0 {
                        let last = head.lines().last().unwrap_or_default();
                        length = last.strip_prefix("Content-Length: ").map_or(length, |n| n.parse().unwrap());
                    }
                    let mut body = vec![0; length];
                    stream.read_exact(&mut body).unwrap();
                    if let Some(answer) = answer(&(head + &String::from_utf8(body).unwrap())) {
                        stream.get_mut().write_all(answer.as_bytes()).unwrap();
                    }
                }
            });
        }

        fn pids(&self) -> Vec<String> {
            let pids = std::fs::read_to_string(self.dir.join("pids")).unwrap_or_default();
            pids.lines().map(str::to_owned).collect()
        }
    }

    impl Drop for Fake {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.dir);
        }
    }

    fn reply(result: &str) -> Option<String> {
        let body = format!(r#"{{"jsonrpc": "2.0", "id": 1, "result": {result}}}"#);
        Some(format!("HTTP/1.1 200 OK\r\ncontent-length: {}\r\n\r\n{body}", body.len()))
    }

    const CAPABLE: &str = r#"{"methods": {"start": "a command"}}"#;

    fn runs(pid: &str) -> bool {
        Path::new("/proc").join(pid).exists()
    }

    #[test]
    fn the_server_is_started_used_and_stopped() {
        let fake = Fake::new("start");
        fake.answer(|request| match request {
            r if r.contains(r#""method":"capabilities""#) => reply(CAPABLE),
            r => {
                assert!(r.contains("Authorization: Bearer ") && r.contains(r#"{"args":["list","فيروز"]}"#));
                reply(r#"{"ok": true, "data": [], "meta": {"warnings": ["w"]}}"#)
            }
        });
        let server = fake.server();
        let envelope = server.command(&args!["list", "فيروز"]).unwrap();
        assert_eq!(envelope.meta.warnings, ["w"]);
        server.command(&args!["list", "فيروز"]).unwrap();
        let pids = fake.pids();
        assert!(pids.len() == 1 && runs(&pids[0]));
        server.close().unwrap();
        assert!(!runs(&pids[0]) && !fake.dir.join("serve.json").exists());
        assert!(server.command(&args!["list"]).is_err(), "nothing starts again");
    }

    #[test]
    fn a_lost_request_is_not_sent_again() {
        let fake = Fake::new("lost");
        let sent = Arc::new(Mutex::new(0));
        let count = sent.clone();
        fake.answer(move |request| {
            if request.contains("capabilities") {
                return reply(CAPABLE);
            }
            *count.lock().unwrap() += 1;
            None
        });
        let server = fake.server();
        let error = server.command(&args!["shuffle", "Mix"]).unwrap_err();
        assert!(error.contains("stopped before it answered"), "{error}");
        assert_eq!(*sent.lock().unwrap(), 1);
        server.close().unwrap();
    }

    #[test]
    fn a_dead_server_is_replaced() {
        let fake = Fake::new("dead");
        // Left by a server that was killed: nothing listens there.
        let gone = TcpListener::bind("127.0.0.1:0").unwrap().local_addr().unwrap();
        let left = format!(r#"{{"url": "http://{gone}", "token": "old"}}"#);
        std::fs::write(fake.dir.join("serve.json"), left).unwrap();
        fake.answer(|request| match request {
            r if r.contains("capabilities") => reply(CAPABLE),
            r if r.contains("Bearer old") => None,
            _ => reply(r#"{"job": 7}"#),
        });
        let server = fake.server();
        assert_eq!(server.start(&args!["sync"]).unwrap(), json!(7));
        server.close().unwrap();
    }

    #[test]
    fn events_are_reported_until_the_end() {
        let fake = Fake::new("events");
        fake.answer(|request| match request {
            r if r.contains("capabilities") => reply(CAPABLE),
            r => {
                assert!(r.starts_with("GET /events HTTP/1.1"));
                let events = ": hello\n\ndata: {\"type\":\"library\",\"playlists\":[\"A\"]}\n\n";
                Some(format!("HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n\r\n{events}"))
            }
        });
        let server = fake.server();
        let seen = Mutex::new(Vec::new());
        server.listen(&|event| {
            if matches!(event, Event::Lost(_)) {
                server.closing.store(true, Ordering::Relaxed);
            }
            seen.lock().unwrap().push(format!("{event:?}"));
        });
        let seen = seen.into_inner().unwrap();
        // The end is not reported when the window closes; here the test noticed it first.
        assert_eq!(seen[..2], ["Connected", "Library"]);
        assert!(seen[2].starts_with("Lost"));
        server.close().unwrap();
    }

    #[test]
    fn a_server_that_does_not_start_says_why() {
        let fake = Fake::new("broken");
        let program = fake.dir.join("musicctl");
        let script = std::fs::read_to_string(&program).unwrap();
        let broken = script.replace("*) echo $$", "*) echo 'ERROR: No space left' >&2; exit 1; echo $$");
        std::fs::write(&program, broken).unwrap();
        let error = fake.server().command(&args!["list"]).unwrap_err();
        assert_eq!(error, "The musicctl server does not start: No space left");
    }
}
