//! Desktop GUI for Tarab.
//!
//! On Windows it opens no black window beside it; only the tests do, which need their output.

#![cfg_attr(not(test), windows_subsystem = "windows")]

mod app;
mod colour;
mod components;
mod fonts;
mod look;
mod nav;
mod platform;
mod screens;
mod state;
mod text;
mod theme;

use std::ffi::OsString;
use std::path::Path;
use std::process::{Command, ExitCode};
use std::sync::Arc;

use platform::alert::alert;
use platform::programs::{FORMER, tarab, this_again};
use state::window::{Window, default_path};

const USAGE: &str = "Usage: tarab-gui [-c CONFIG]

Options:
  -c, --config CONFIG  Tarab config file (default: the one Tarab finds)
  -h, --help           Show this help
  -V, --version        Show the version

Environment:
  TARAB  The Tarab program to run (default: tarab, from PATH)";

/// Without a config that is there, Tarab would fall back to its default one, and so to another library.
fn main() -> ExitCode {
    let again = this_again();
    let mut args = std::env::args_os().skip(1);
    let mut config = None;
    while let Some(arg) = args.next() {
        match (arg.to_str(), args.next()) {
            (Some("-h" | "--help"), _) => {
                println!("{USAGE}");
                return ExitCode::SUCCESS;
            }
            (Some("-V" | "--version"), _) => {
                println!(
                    "{} {}",
                    own_name(&std::env::args_os().next().unwrap_or_default()),
                    state::news::VERSION
                );
                return ExitCode::SUCCESS;
            }
            (Some("-c" | "--config"), Some(path)) => config = Some(path),
            _ => {
                eprintln!("{USAGE}");
                return ExitCode::from(2);
            }
        }
    }
    if let Some(path) = config.as_ref().filter(|path| !Path::new(path).is_file()) {
        alert(&format!("no such config file: {}", path.to_string_lossy()));
        return ExitCode::from(2);
    }
    match run(config, again) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            alert(&error);
            ExitCode::FAILURE
        }
    }
}

/// What the version is said of: an update of 0.4.2 or older only knows the answer of `musicctl-gui`.
fn own_name(started_as: &std::ffi::OsStr) -> String {
    let former = format!("{FORMER}-gui");
    let is_former = Path::new(started_as).file_stem().is_some_and(|stem| stem == former.as_str());
    if is_former { former } else { "tarab-gui".into() }
}

/// Opens the GUI until it is closed, and `again` if the user wants that.
fn run(config: Option<OsString>, again: std::io::Result<Command>) -> Result<(), String> {
    let named = std::env::var_os("TARAB").or_else(|| std::env::var_os("MUSICCTL"));
    let program = named.unwrap_or_else(tarab);
    let other_settings = config.is_some();
    let client = Arc::new(state::server::Server::new(program, config));
    let window = Window::load(default_path());
    let (options, gui) = app::opened(client.clone(), window, other_settings);
    let wants_again = gui.again.clone();
    let result = cpui::run(options, gui).map_err(|e| e.to_string());
    let stopped = client.close();
    let opened = if wants_again.get() { open_again(again) } else { Ok(()) };
    result.and(stopped).and(opened)
}

fn open_again(program: std::io::Result<Command>) -> Result<(), String> {
    let started = program.and_then(|mut program| program.spawn());
    started.map(drop).map_err(|error| format!("The GUI did not start again: {error}. Open it yourself."))
}

#[cfg(test)]
mod tests {
    use super::own_name;

    #[test]
    fn the_version_is_said_of_the_name_that_was_started() {
        for (started, name) in [
            ("/home/me/.local/bin/musicctl-gui", "musicctl-gui"),
            ("musicctl-gui.exe", "musicctl-gui"),
            ("./tarab-gui", "tarab-gui"),
            ("", "tarab-gui"),
        ] {
            assert_eq!(own_name(started.as_ref()), name);
        }
    }
}
