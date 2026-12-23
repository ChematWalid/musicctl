//! Desktop GUI for musicctl.

// No black window beside it on Windows; tests need their output.
#![cfg_attr(not(test), windows_subsystem = "windows")]

mod app;
mod colour;
mod components;
mod nav;
mod platform;
mod screens;
mod state;
mod text;
mod theme;

use std::path::Path;
use std::process::ExitCode;
use std::sync::Arc;

use platform::alert::alert;
use platform::programs::musicctl;
use state::window::{Window, default_path};

const USAGE: &str = "Usage: musicctl-gui [-c CONFIG]

Options:
  -c, --config CONFIG  musicctl config file (default: the one musicctl finds)
  -h, --help           Show this help

Environment:
  MUSICCTL  The musicctl program to run (default: musicctl, from PATH)";

fn main() -> ExitCode {
    let mut args = std::env::args_os().skip(1);
    let mut config = None;
    while let Some(arg) = args.next() {
        match (arg.to_str(), args.next()) {
            (Some("-h" | "--help"), _) => {
                println!("{USAGE}");
                return ExitCode::SUCCESS;
            }
            (Some("-c" | "--config"), Some(path)) => config = Some(path),
            _ => {
                eprintln!("{USAGE}");
                return ExitCode::from(2);
            }
        }
    }
    // musicctl falls back to its default config, and so to another library, when this one is missing.
    if let Some(path) = config.as_ref().filter(|path| !Path::new(path).is_file()) {
        alert(&format!("no such config file: {}", path.to_string_lossy()));
        return ExitCode::from(2);
    }
    let program = std::env::var_os("MUSICCTL").unwrap_or_else(musicctl);
    let client = Arc::new(state::server::Server::new(program, config));
    let window = Window::load(default_path());
    let result = cpui::run(app::options(&window.state), app::Gui::new(client.clone(), window));
    let stopped = client.close();
    match result.map_err(|e| e.to_string()).and(stopped) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            alert(&error);
            ExitCode::FAILURE
        }
    }
}
