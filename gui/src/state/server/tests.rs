use std::io::{BufReader, Read, Write};
use std::net::TcpListener;
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::sync::Arc;

use super::*;
use crate::args;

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
   cat > /dev/null; rm "{path}/serve.json" ;;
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
            assert!(r.contains("X-Musicctl-Client: gui\r\n"), "`activity` knows the window by it");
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

#[test]
fn a_musicctl_that_does_not_know_the_option_is_too_old() {
    let fake = Fake::new("old");
    let program = fake.dir.join("musicctl");
    let script = std::fs::read_to_string(&program).unwrap();
    let refuses = "*) echo 'musicctl: error: unrecognized arguments: --with-stdin' >&2; exit 2; echo $$";
    std::fs::write(&program, script.replace("*) echo $$", refuses)).unwrap();
    let error = fake.server().command(&args!["list"]).unwrap_err();
    assert_eq!(error, "This musicctl is too old for this window: update it.");
}

#[test]
fn a_preview_and_the_music_below_it_end_with_the_window() {
    let fake = Fake::new("preview");
    let stops = Arc::new(std::sync::atomic::AtomicUsize::new(0));
    let counted = stops.clone();
    fake.answer(move |request| {
        if request.contains(r#""method":"capabilities""#) {
            return reply(CAPABLE);
        }
        let stop = request.contains(r#"{"args":["player","stop","--player","mpv"]}"#);
        counted.fetch_add(usize::from(stop), Ordering::Relaxed);
        reply(r#"{"ok": true, "data": {}, "meta": {"warnings": []}}"#)
    });
    let server = fake.server();
    server.command(&args!["list"]).unwrap();
    server.own_player(Some("mpv"));
    server.own_preview(Some("mpv"));
    server.close().unwrap();
    assert_eq!(stops.load(Ordering::Relaxed), 2);
}
