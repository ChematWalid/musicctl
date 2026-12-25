//! Requests to the server: JSON-RPC over HTTP/1.1.
//!
//! The HTTP client is written here: it talks to one known local server, so a crate (ureq brings
//! nine) would add more code than it saves.

use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::path::Path;
use std::time::Duration;

use serde::Deserialize;
use serde_json::{Value, json};

use crate::args;
use crate::state::envelope::{Envelope, read};

/// `serve.json`.
#[derive(Clone, Debug, PartialEq, Deserialize)]
pub struct Address {
    url: String,
    token: String,
}

/// Why a request got no answer.
pub enum Lost {
    /// It never reached the server, so it can be sent again.
    Unsent(String),
    Unanswered(String),
}

impl Address {
    /// Sends a request; returns the status, the length of the body and its start.
    ///
    /// Without a length, it is read until the connection closes.
    pub fn send(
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
             X-Musicctl-Client: gui\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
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
        let mut length = u64::MAX;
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
    pub fn call(&self, method: &str, params: &Value) -> Result<Result<Value, String>, Lost> {
        self.call_within(method, params, None)
    }

    /// When another server took over this port, this one has ended.
    fn call_within(
        &self,
        method: &str,
        params: &Value,
        timeout: Option<Duration>,
    ) -> Result<Result<Value, String>, Lost> {
        let request = json!({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).to_string();
        let (status, length, answer) = self.send("POST /", Some(&request), timeout)?;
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
pub fn serves(address: &Address, config: &Path) -> bool {
    let question = json!({"args": args!["config", "path"]});
    let answer = address.call_within("command", &question, Some(Duration::from_secs(5)));
    let envelope = answer.ok().and_then(Result::ok).and_then(|value| read::<Envelope>(value).ok());
    envelope.is_some_and(|e| !e.meta.dry_run && e.data["path"].as_str().map(Path::new) == Some(config))
        && is_new_enough(address)
}

/// Whether it has all that this GUI asks for: the method that came last stands for the others.
pub fn is_new_enough(address: &Address) -> bool {
    matches!(address.call("capabilities", &json!({})), Ok(Ok(it)) if !it["methods"]["cancel_request"].is_null())
}
