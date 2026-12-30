//! Starting other programs.

use std::ffi::{OsStr, OsString};
use std::process::Command;

/// What Tarab was called.
pub const FORMER: &str = "musicctl";

/// A program that opens no window of its own: Windows shows a black one for those made for the terminal.
pub fn command(program: impl AsRef<OsStr>) -> Command {
    #[cfg_attr(unix, expect(unused_mut, reason = "only Windows needs an option"))]
    let mut command = Command::new(program);
    #[cfg(windows)]
    std::os::windows::process::CommandExt::creation_flags(&mut command, CREATE_NO_WINDOW);
    command
}

/// The same, but Ctrl+C in the terminal of this program is not for that one.
pub fn command_apart(program: impl AsRef<OsStr>) -> Command {
    let mut command = command(program);
    #[cfg(unix)]
    std::os::unix::process::CommandExt::process_group(&mut command, 0);
    #[cfg(windows)]
    std::os::windows::process::CommandExt::creation_flags(
        &mut command,
        CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP,
    );
    command
}

/// This program with the arguments that it has. Ask at the start: an update may put another file in its place.
pub fn this_again() -> std::io::Result<Command> {
    let mut command = command_apart(std::env::current_exe()?);
    command.args(std::env::args_os().skip(1));
    Ok(command)
}

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;
#[cfg(windows)]
const CREATE_NEW_PROCESS_GROUP: u32 = 0x0000_0200;

/// Tarab, which the system finds in PATH: under its former name if it is only there, as after a `git pull`.
#[cfg(unix)]
pub fn tarab() -> OsString {
    let path = std::env::var_os("PATH").unwrap_or_default();
    let is_there = |name: &str| std::env::split_paths(&path).any(|folder| folder.join(name).is_file());
    if is_there(FORMER) && !is_there("tarab") { FORMER.into() } else { "tarab".into() }
}

/// Tarab: the one that the installer put beside this program, else that in PATH.
#[cfg(windows)]
pub fn tarab() -> OsString {
    let beside = std::env::current_exe().map(|own| own.with_file_name("tarab.exe"));
    beside.ok().filter(|path| path.is_file()).map_or_else(|| "tarab".into(), OsString::from)
}
