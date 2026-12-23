//! Gives the program its icon and its version on Windows.

fn main() {
    println!("cargo:rerun-if-changed=assets/icon.png");
    #[cfg(windows)]
    describe();
}

#[cfg(windows)]
fn describe() {
    let icon = std::path::Path::new(&std::env::var("OUT_DIR").unwrap()).join("musicctl.ico");
    std::fs::write(&icon, as_ico(&std::fs::read("assets/icon.png").unwrap())).unwrap();
    winresource::WindowsResource::new()
        .set_icon(icon.to_str().unwrap())
        .set("ProductName", "musicctl")
        .set("FileDescription", "musicctl")
        .compile()
        .unwrap();
}

/// An .ico file with one square picture, `png`: a header, one entry, the picture as it is.
#[cfg(windows)]
fn as_ico(png: &[u8]) -> Vec<u8> {
    const HEADERS: u32 = 6 + 16;
    let side = u8::try_from(u32::from_be_bytes(png[16..20].try_into().unwrap())).unwrap();
    let mut ico = vec![0, 0, 1, 0, 1, 0, side, side, 0, 0, 1, 0, 32, 0];
    ico.extend(u32::try_from(png.len()).unwrap().to_le_bytes());
    ico.extend(HEADERS.to_le_bytes());
    ico.extend(png);
    ico
}
