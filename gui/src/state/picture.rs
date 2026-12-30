//! Pictures from files that anyone may have made: checked, read and scaled to a square.

use std::fs::File;
use std::io::Read;
use std::path::Path;

use cpui::Bitmap;

use crate::colour::{Palette, palette};

/// Largest file, as Tarab gives them.
const LARGEST_FILE: u64 = 20 << 20;
/// Most pixels along one side. Reading one takes 4 bytes a pixel: at most 64 MiB.
const LARGEST_SIDE: u32 = 4096;
/// The side of the picture whose colours are looked at.
const GLANCE: u32 = 48;

/// A cover as it is drawn.
#[derive(Clone)]
pub struct Picture {
    pub bitmap: Bitmap,
    pub palette: Option<Palette>,
}

/// The middle square of the picture at `path`, `side` pixels wide and high.
pub fn read_picture(path: &Path, side: u32) -> Result<Picture, String> {
    let mut bytes = Vec::new();
    let file = File::open(path).map_err(|e| e.to_string())?;
    file.take(LARGEST_FILE + 1).read_to_end(&mut bytes).map_err(|e| e.to_string())?;
    if bytes.len() as u64 > LARGEST_FILE {
        return Err("the file is too large".into());
    }
    let full = decode(&bytes)?;
    let scaled = |side| {
        let (width, height) = full.size();
        Bitmap::from_rgba(side, side, scale(full.rgba(), (width, height), side)).ok_or("no pixels")
    };
    Ok(Picture { bitmap: scaled(side)?, palette: palette(scaled(GLANCE)?.rgba()) })
}

fn decode(bytes: &[u8]) -> Result<Bitmap, String> {
    let (kind, width, height) = header(bytes).ok_or("not a JPEG, PNG or WebP picture")?;
    if width == 0 || height == 0 || width > LARGEST_SIDE || height > LARGEST_SIDE {
        return Err(format!("{width} × {height} pixels are too many"));
    }
    let bitmap = match kind {
        Kind::Png => Bitmap::from_png(bytes),
        Kind::Jpeg => Bitmap::from_jpeg(bytes),
        Kind::WebP => Bitmap::from_webp(bytes),
    };
    bitmap.map_err(|e| e.to_string())
}

#[derive(Debug, PartialEq)]
enum Kind {
    Png,
    Jpeg,
    WebP,
}

/// The format, width and height that the first bytes tell, so that nothing large is decoded.
fn header(bytes: &[u8]) -> Option<(Kind, u32, u32)> {
    let (kind, (width, height)) = if bytes.starts_with(b"\x89PNG\r\n\x1a\n") {
        (Kind::Png, (big(bytes, 16, 4)?, big(bytes, 20, 4)?))
    } else if bytes.starts_with(b"RIFF") && bytes.get(8..12)? == b"WEBP" {
        (Kind::WebP, webp_size(bytes)?)
    } else if bytes.starts_with(b"\xff\xd8") {
        (Kind::Jpeg, jpeg_size(bytes)?)
    } else {
        return None;
    };
    Some((kind, width, height))
}

/// The number of `count` bytes from `at`, the most significant one first.
fn big(bytes: &[u8], at: usize, count: usize) -> Option<u32> {
    let bytes = bytes.get(at..at + count)?;
    Some(bytes.iter().fold(0, |value, &byte| value << 8 | u32::from(byte)))
}

/// Like [`big`], the least significant one first.
fn little(bytes: &[u8], at: usize, count: usize) -> Option<u32> {
    let bytes = bytes.get(at..at + count)?;
    Some(bytes.iter().rev().fold(0, |value, &byte| value << 8 | u32::from(byte)))
}

fn webp_size(bytes: &[u8]) -> Option<(u32, u32)> {
    match bytes.get(12..16)? {
        b"VP8X" => Some((little(bytes, 24, 3)? + 1, little(bytes, 27, 3)? + 1)),
        b"VP8L" => {
            let bits = little(bytes, 21, 4)?;
            Some(((bits & 0x3fff) + 1, (bits >> 14 & 0x3fff) + 1))
        }
        b"VP8 " => Some((little(bytes, 26, 2)? & 0x3fff, little(bytes, 28, 2)? & 0x3fff)),
        _ => None,
    }
}

/// Segments start with 0xff, which may be repeated, and their kind.
fn jpeg_size(bytes: &[u8]) -> Option<(u32, u32)> {
    let mut at = 2;
    loop {
        while bytes.get(at)? == &0xff && bytes.get(at + 1)? == &0xff {
            at += 1;
        }
        match (bytes.get(at)?, bytes.get(at + 1)?) {
            (0xff, 0xc4 | 0xc8 | 0xcc) => {}
            (0xff, 0xc0..=0xcf) => return Some((big(bytes, at + 7, 2)?, big(bytes, at + 5, 2)?)),
            (0xff, 0xda) => return None,
            (0xff, _) => {}
            _ => return None,
        }
        at += 2 + big(bytes, at + 2, 2)? as usize;
    }
}

/// The middle square of `rgba`, `side` pixels wide and high: each is the mean of those it covers.
///
/// `spans` tells for each pixel where it starts and ends in the source, in 1/256 of a pixel, and what it has
/// of each. It goes along the rows first, then along the columns.
fn scale(rgba: &[u8], (width, height): (u32, u32), side: u32) -> Vec<u8> {
    let square = width.min(height);
    let (left, top) = ((width - square) / 2, (height - square) / 2);
    let step = f64::from(square) / f64::from(side);
    let spans: Vec<Vec<(u32, u32)>> = (0..side)
        .map(|i| {
            let (from, to) = ((f64::from(i) * step * 256.0) as u32, (f64::from(i + 1) * step * 256.0) as u32);
            let last = (to.max(from + 1) - 1) / 256;
            (from / 256..=last.min(square - 1))
                .map(|p| (p, to.max(from + 1).min((p + 1) * 256) - from.max(p * 256)))
                .collect()
        })
        .collect();
    let mut rows = vec![[0_u16; 4]; (side * square) as usize];
    for y in 0..square {
        let line = &rgba[((top + y) * width + left) as usize * 4..][..square as usize * 4];
        for (out, span) in rows[(y * side) as usize..].iter_mut().zip(&spans) {
            *out = mean(span, |p| {
                let at = p as usize * 4;
                [line[at], line[at + 1], line[at + 2], line[at + 3]].map(|v| u16::from(v) << 8)
            });
        }
    }
    let mut out = Vec::with_capacity((side * side) as usize * 4);
    for span in &spans {
        for x in 0..side {
            out.extend(mean(span, |p| rows[(p * side + x) as usize]).map(|v| (v >> 8) as u8));
        }
    }
    out
}

fn mean(span: &[(u32, u32)], at: impl Fn(u32) -> [u16; 4]) -> [u16; 4] {
    let (mut sum, mut total) = ([0_u64; 4], 0_u64);
    for &(p, share) in span {
        total += u64::from(share);
        for (sum, value) in sum.iter_mut().zip(at(p)) {
            *sum += u64::from(value) * u64::from(share);
        }
    }
    sum.map(|v| (v / total.max(1)) as u16)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The JPEG has an APP0 segment, a table, padding, then the frame: 300 high, 200 wide.
    #[test]
    fn sizes_are_read_from_headers() {
        let icon = include_bytes!("../../assets/icons/128.png");
        assert_eq!(header(icon), Some((Kind::Png, 128, 128)));
        let jpeg = b"\xff\xd8\xff\xe0\0\x04ab\xff\xc4\0\x03x\xff\xff\xc2\0\x0b\x08\x01\x2c\0\xc8\x03";
        assert_eq!(header(jpeg), Some((Kind::Jpeg, 200, 300)));
        let webp = |rest: &[u8]| header(&[b"RIFF\0\0\0\0WEBP", rest].concat());
        let canvas = webp(b"VP8X\0\0\0\0\0\0\0\0\x1f\x03\0\x57\x02\0");
        assert_eq!(canvas, Some((Kind::WebP, 800, 600)));
        assert_eq!(webp(b"VP8L\0\0\0\0\x2f\0\0\0\0"), Some((Kind::WebP, 1, 1)));
        assert_eq!(webp(b"VP8 \0\0\0\0\0\0\0\x9d\x01\x2a\x20\x03\x58\x02"), Some((Kind::WebP, 800, 600)));
        for cut in 0..icon.len().min(24) {
            assert_eq!(header(&icon[..cut]), None);
            assert_eq!(header(&jpeg[..cut.min(20)]), None);
        }
    }

    #[test]
    fn pictures_that_claim_to_be_huge_are_not_decoded() {
        let mut png = include_bytes!("../../assets/icons/128.png").to_vec();
        png[16..20].copy_from_slice(&60_000_u32.to_be_bytes());
        assert_eq!(decode(&png).unwrap_err(), "60000 × 128 pixels are too many");
        assert!(decode(b"<svg/>").is_err());
    }

    /// The columns are red, black, white and green; the middle two make the square. Then it is made larger
    /// than the source.
    #[test]
    fn the_middle_is_kept_and_averaged() {
        let row = [[255, 0, 0, 255], [0, 0, 0, 255], [255, 255, 255, 255], [0, 255, 0, 255]];
        let rgba: Vec<u8> = [row, row].concat().concat();
        assert_eq!(scale(&rgba, (4, 2), 1), [127, 127, 127, 255]);
        assert_eq!(scale(&rgba, (4, 2), 2), [row[1], row[2], row[1], row[2]].concat());
        let large = scale(&rgba, (4, 2), 4);
        assert_eq!((&large[..4], &large[12..16]), (&row[1][..], &row[2][..]));
    }
}
