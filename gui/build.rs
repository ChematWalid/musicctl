//! Gives the program its icon and its version on Windows.

fn main() {
    println!("cargo:rerun-if-changed=assets/tarab.ico");
    #[cfg(windows)]
    describe();
}

#[cfg(windows)]
fn describe() {
    winresource::WindowsResource::new()
        .set_icon("assets/tarab.ico")
        .set("ProductName", "Tarab")
        .set("FileDescription", "Tarab")
        .compile()
        .unwrap();
}
