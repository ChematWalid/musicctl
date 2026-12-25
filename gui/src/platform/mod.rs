//! What depends on the operating system, one file per job. Nothing else in the window asks which one it is
//! (`tests/test_architecture.py`).

pub mod alert;
pub mod browser;
pub mod files;
pub mod folders;
pub mod programs;
pub mod settings;
#[cfg(test)]
pub mod stand_in;
pub mod title_bar;
