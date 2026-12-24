//! What the user chose for all programs. CPUI asks for none of it.
//!
//! shortcut: read at the start only. Leave it to CPUI once that knows.

use super::programs::command;

/// Whether the user turned animations off, where GNOME and most programs look for that; not in KDE's own
/// settings.
#[cfg(unix)]
pub fn wants_no_motion() -> bool {
    said("gsettings", &["get", "org.gnome.desktop.interface", "enable-animations"]).trim() == "false"
}

/// Whether the clock has a morning and an afternoon. Without glibc's `locale` nobody knows: then it counts
/// to 24, as most of the world does.
#[cfg(unix)]
pub fn counts_to_twelve() -> bool {
    has_halves(&said("locale", &["t_fmt"]))
}

/// "Animation effects" in the settings of Windows.
#[cfg(windows)]
pub fn wants_no_motion() -> bool {
    let answer = said("reg", &["query", r"HKCU\Control Panel\Desktop", "/v", "UserPreferencesMask"]);
    is_still(value(&answer))
}

/// Whether the clock has a morning and an afternoon.
#[cfg(windows)]
pub fn counts_to_twelve() -> bool {
    let answer = said("reg", &["query", r"HKCU\Control Panel\International", "/v", "sShortTime"]);
    has_halves(value(&answer))
}

/// What a program prints; nothing when it is not there.
fn said(program: &str, args: &[&str]) -> String {
    let output = command(program).args(args).output();
    output.map(|said| String::from_utf8_lossy(&said.stdout).into_owned()).unwrap_or_default()
}

/// Whether a time in this format of `strftime` has a morning and an afternoon.
#[cfg(unix)]
fn has_halves(format: &str) -> bool {
    ["%r", "%I", "%l", "%p", "%P"].iter().any(|part| format.contains(part))
}

/// The same for a format of Windows, such as `h:mm tt`; what is between `'` is only text.
#[cfg(windows)]
fn has_halves(format: &str) -> bool {
    format.split('\'').step_by(2).any(|part| part.contains('h'))
}

/// The value in an answer of `reg query`: `    sShortTime    REG_SZ    h:mm tt`.
#[cfg(windows)]
fn value(answer: &str) -> &str {
    let after_type = answer.split_once("REG_").and_then(|(_, rest)| rest.split_once("    "));
    after_type.map_or("", |(_, value)| value.lines().next().unwrap_or_default().trim())
}

/// Whether this `UserPreferencesMask` has no client area animations: bit 1 of its fifth byte.
#[cfg(windows)]
fn is_still(mask: &str) -> bool {
    mask.get(8..10).and_then(|byte| u8::from_str_radix(byte, 16).ok()).is_some_and(|byte| byte & 2 == 0)
}

#[cfg(all(test, unix))]
mod tests {
    use super::*;

    /// These are the formats of en_US, ar_SA, de_DE and C, and what comes when it is not known.
    #[test]
    fn the_clock_is_that_of_the_system() {
        let formats = ["%r", "%Z %I:%M:%S ", "%T", "%H:%M:%S", ""];
        assert_eq!(formats.map(has_halves), [true, true, false, false, false]);
    }
}

#[cfg(all(test, windows))]
mod tests {
    use super::*;

    #[test]
    fn the_clock_is_that_of_the_system() {
        let answer = "\r\nHKEY_CURRENT_USER\\Control Panel\\International\r\n    sShortTime    REG_SZ    h:mm tt\r\n\r\n";
        assert_eq!(value(answer), "h:mm tt");
        assert!(has_halves("h:mm tt") && has_halves("hh:mm"));
        assert!(!has_halves("HH:mm") && !has_halves("HH 'h' mm") && !has_halves(value("ERROR")));
    }

    #[test]
    fn animations_are_one_bit() {
        assert!(!is_still("9E1E078012000000") && is_still("9012038010000000"));
        assert!(!is_still(""), "nobody said so");
    }

    #[test]
    fn this_computer_answers() {
        let answer = said("reg", &["query", r"HKCU\Control Panel\International", "/v", "sShortTime"]);
        assert!(value(&answer).contains("mm"), "{answer}");
    }
}
