//! Desktop GUI for musicctl.

mod app;
mod client;

use std::ffi::OsString;
use std::path::Path;
use std::process::ExitCode;
use std::sync::Arc;

use client::Client;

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
        eprintln!("musicctl-gui: no such config file: {}", path.to_string_lossy());
        return ExitCode::from(2);
    }
    let program = std::env::var_os("MUSICCTL").unwrap_or_else(|| OsString::from("musicctl"));
    let client = Arc::new(client::Subprocess::new(program, config));
    let result = cpui::run(app::options(), app::Gui::new(client.clone()));
    // The player has no window of its own, so nothing else could stop it.
    let stopped = client.stop();
    match result.map_err(|e| e.to_string()).and(stopped) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("musicctl-gui: {error}");
            ExitCode::FAILURE
        }
    }
}
