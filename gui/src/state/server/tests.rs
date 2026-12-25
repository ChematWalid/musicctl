use std::io::{BufReader, Read, Write};
use std::net::TcpListener;
use std::path::PathBuf;
use std::sync::Arc;

use super::*;
use crate::args;
use crate::platform::stand_in;

/// A `musicctl` whose server is played by this test; it only says where that is, and waits.
struct Fake {
    dir: PathBuf,
    program: PathBuf,
    listener: Arc<TcpListener>,
}

impl Fake {
    fn new(name: &str) -> Fake {
        let dir = std::env::temp_dir().join(format!("musicctl-gui-test-{}-{name}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let program = stand_in::put(&dir);
        let fake = Fake { dir, program, listener: Arc::new(listener) };
        let paths = json!({"path": fake.dir.join("config.toml"), "state_dir": fake.dir});
        fake.write("paths.json", &json!({"ok": true, "data": paths, "meta": {}}).to_string());
        let url = format!("http://{}", fake.listener.local_addr().unwrap());
        fake.write("new.json", &json!({"url": url, "token": "new"}).to_string());
        fake
    }

    fn write(&self, name: &str, text: &str) {
        std::fs::write(self.dir.join(name), text).unwrap();
    }

    fn server(&self) -> Server {
        Server::new(self.program.clone().into(), None)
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

    fn starts(&self) -> usize {
        std::fs::read_to_string(self.dir.join("starts")).unwrap_or_default().lines().count()
    }

    /// Whether it is there and has not come to its end.
    fn runs(&self) -> bool {
        self.dir.join("serve.json").exists()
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

/// Where nothing listens. A port that was free a moment ago may belong to the server of another test by now.
const NOBODY: &str = "http://127.0.0.1:1";

const CAPABLE: &str = r#"{"methods": {"cancel_request": "a command"}}"#;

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
    assert!(fake.starts() == 1 && fake.runs());
    server.close().unwrap();
    assert!(!fake.runs(), "it saw its input close");
    assert!(server.command(&args!["list"]).is_err(), "nothing starts again");
}

#[test]
fn a_lost_request_is_not_sent_again() {
    let fake = Fake::new("lost");
    let sent = Arc::new(Mutex::new(Vec::new()));
    let noted = sent.clone();
    fake.answer(move |request| {
        if request.contains("capabilities") {
            return reply(CAPABLE);
        }
        noted.lock().unwrap().push(request.to_owned());
        None
    });
    let server = fake.server();
    let error = server.command(&args!["shuffle", "Mix"]).unwrap_err();
    assert!(error.contains("stopped before it answered"), "{error}");
    assert_eq!(sent.lock().unwrap().len(), 1);
    let error = server.secret("lastfm.api_key", Some("made-up-value")).unwrap_err();
    assert!(!error.contains("made-up-value"), "{error}");
    let sent = std::mem::take(&mut *sent.lock().unwrap());
    let [_, secret] = &sent[..] else { panic!("sent {} times", sent.len()) };
    assert!(secret.contains(r#""method":"secret""#) && secret.contains(r#""value":"made-up-value""#));
    server.close().unwrap();
}

#[test]
fn a_dead_server_is_replaced() {
    let fake = Fake::new("dead");
    fake.write("serve.json", &json!({"url": NOBODY, "token": "old"}).to_string());
    fake.answer(|request| match request {
        r if r.contains("capabilities") => reply(CAPABLE),
        r if r.contains("Bearer old") => None,
        _ => reply(r#"{"job": 7, "entry": "a1"}"#),
    });
    let server = fake.server();
    let started = server.start(&args!["sync"], "Sync").unwrap();
    assert_eq!((started.job, started.entry.as_str()), (json!(7), "a1"));
    server.close().unwrap();
}

/// The end is not reported when the window closes; here the test may notice it first.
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
    assert!(
        matches!(&seen[..], [a, b, c] if a == "Connected" && b == "Library" && c.starts_with("Lost")),
        "{seen:?}"
    );
    server.close().unwrap();
}

#[test]
fn a_server_that_does_not_start_says_why() {
    let fake = Fake::new("broken");
    fake.write("error", "Reading\nERROR: No space left\n");
    let error = fake.server().command(&args!["list"]).unwrap_err();
    assert_eq!(error, "The musicctl server does not start: No space left");
}

#[test]
fn a_musicctl_that_does_not_know_the_option_is_too_old() {
    let fake = Fake::new("old");
    fake.write("error", "usage: musicctl\nmusicctl: error: unrecognized arguments: --with-stdin\n");
    let error = fake.server().command(&args!["list"]).unwrap_err();
    assert_eq!(error, "This musicctl is too old for this GUI: update it.");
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

#[test]
fn what_starts_apart_goes_on_without_the_gui_or_says_why_not() {
    let fake = Fake::new("apart");
    let server = fake.server();
    server.start_apart(&args!["update", "install"]).unwrap();
    server.close().unwrap();
    let started = Instant::now();
    while fake.starts() == 0 || fake.runs() {
        assert!(started.elapsed() < Duration::from_secs(20), "it did not run to its end");
        sleep(Duration::from_millis(10));
    }
    let missing = Server::new(fake.dir.join("nothing").into(), None);
    assert!(missing.start_apart(&args!["update"]).unwrap_err().starts_with("Cannot run "));
}
