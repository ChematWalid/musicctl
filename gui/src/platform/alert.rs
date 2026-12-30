//! Why the window does not open, for somebody who may have no terminal in front of them.

/// Tells `error` and returns when that is done.
pub fn alert(error: &str) {
    eprintln!("tarab-gui: {error}");
    #[cfg(windows)]
    in_a_dialog(error);
}

/// On Windows the program has no terminal, so that no black window opens beside it.
///
/// The text goes through the environment: nothing in it can be read as a command.
#[cfg(windows)]
fn in_a_dialog(error: &str) {
    let script = "Add-Type -AssemblyName System.Windows.Forms; \
                  [void][System.Windows.Forms.MessageBox]::Show($env:TARAB_ALERT, 'Tarab')";
    let shown = super::programs::command("powershell")
        .args(["-NoProfile", "-NonInteractive", "-Command", script])
        .env("TARAB_ALERT", error)
        .status();
    if let Err(why) = shown {
        eprintln!("tarab-gui: no dialog for that: {why}");
    }
}
