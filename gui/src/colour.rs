//! Colours as people see them: lightness, chroma and hue (OKLab), contrast, and what stands out in
//! a picture.

use cpui::Color;

/// A colour in OKLab: `l` is the lightness people see (0 to 1), `a` and `b` the hue and chroma.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Lab {
    pub l: f32,
    pub a: f32,
    pub b: f32,
}

impl Lab {
    /// `hue` in radians.
    pub fn lch(l: f32, chroma: f32, hue: f32) -> Lab {
        Lab { l, a: chroma * hue.cos(), b: chroma * hue.sin() }
    }

    pub fn of(color: Color) -> Lab {
        Lab::of_linear([color.r, color.g, color.b].map(to_linear))
    }

    fn of_linear([r, g, b]: [f32; 3]) -> Lab {
        let l = (0.412_221_46 * r + 0.536_332_55 * g + 0.051_445_995 * b).cbrt();
        let m = (0.211_903_5 * r + 0.680_699_5 * g + 0.107_396_96 * b).cbrt();
        let s = (0.088_302_46 * r + 0.281_718_85 * g + 0.629_978_7 * b).cbrt();
        Lab {
            l: 0.210_454_26 * l + 0.793_617_8 * m - 0.004_072_047 * s,
            a: 1.977_998_5 * l - 2.428_592_2 * m + 0.450_593_7 * s,
            b: 0.025_904_037 * l + 0.782_771_77 * m - 0.808_675_77 * s,
        }
    }

    fn linear(self) -> [f32; 3] {
        let l = (self.l + 0.396_337_78 * self.a + 0.215_803_76 * self.b).powi(3);
        let m = (self.l - 0.105_561_346 * self.a - 0.063_854_17 * self.b).powi(3);
        let s = (self.l - 0.089_484_18 * self.a - 1.291_485_5 * self.b).powi(3);
        [
            4.076_741_7 * l - 3.307_711_6 * m + 0.230_969_94 * s,
            -1.268_438 * l + 2.609_757_4 * m - 0.341_319_4 * s,
            -0.004_196_086_3 * l - 0.703_418_6 * m + 1.707_614_7 * s,
        ]
    }

    pub fn chroma(self) -> f32 {
        self.a.hypot(self.b)
    }

    pub fn hue(self) -> f32 {
        self.b.atan2(self.a)
    }

    /// `t` of the way (0 to 1) to `other`.
    pub fn mix(self, other: Lab, t: f32) -> Lab {
        let mix = |from: f32, to: f32| from + (to - from) * t;
        Lab { l: mix(self.l, other.l), a: mix(self.a, other.a), b: mix(self.b, other.b) }
    }

    /// The colour on a screen, with as much of the chroma as a screen can show, in the 8 bits a
    /// channel that are drawn.
    pub fn color(self) -> Color {
        let shows = |c: f32| {
            let lab = Lab { a: self.a * c, b: self.b * c, ..self };
            lab.linear().iter().all(|v| (-0.0005..=1.0005).contains(v))
        };
        let mut chroma = 1.0;
        if !shows(1.0) {
            let (mut low, mut high) = (0.0, 1.0);
            for _ in 0..12 {
                let middle = (low + high) / 2.0;
                if shows(middle) { low = middle } else { high = middle }
            }
            chroma = low;
        }
        let lab = Lab { a: self.a * chroma, b: self.b * chroma, ..self };
        let [r, g, b] = lab.linear().map(|v| (to_screen(v.clamp(0.0, 1.0)) * 255.0).round() / 255.0);
        Color { r, g, b, a: 1.0 }
    }
}

fn to_linear(v: f32) -> f32 {
    if v <= 0.04045 { v / 12.92 } else { ((v + 0.055) / 1.055).powf(2.4) }
}

fn to_screen(v: f32) -> f32 {
    if v <= 0.003_130_8 { v * 12.92 } else { 1.055 * v.powf(1.0 / 2.4) - 0.055 }
}

fn luminance(color: Color) -> f32 {
    let [r, g, b] = [color.r, color.g, color.b].map(to_linear);
    0.2126 * r + 0.7152 * g + 0.0722 * b
}

/// The contrast of WCAG 2 between two opaque colours: from 1 to 21.
pub fn contrast(one: Color, other: Color) -> f32 {
    let (one, other) = (luminance(one), luminance(other));
    (one.max(other) + 0.05) / (one.min(other) + 0.05)
}

/// `color` as it is, or as little lighter (`up`) or darker as reads on all of `backgrounds` with
/// the contrast `least`. Where only the other end can be read, it goes there.
pub fn readable(color: Lab, backgrounds: &[Color], least: f32, up: bool) -> Color {
    let reads = |color: Color| backgrounds.iter().all(|&back| contrast(color, back) >= least);
    let end = |up: bool| if up { 1.0 } else { 0.0 };
    let can_be = |up: bool| reads(Lab { l: end(up), ..color }.color());
    let end = end(if can_be(up) || !can_be(!up) { up } else { !up });
    let at = |t: f32| Lab { l: color.l + (end - color.l) * t, ..color }.color();
    if reads(at(0.0)) {
        return at(0.0);
    }
    let (mut short, mut far) = (0.0, 1.0);
    for _ in 0..12 {
        let middle = (short + far) / 2.0;
        if reads(at(middle)) { far = middle } else { short = middle }
    }
    at(far)
}

/// What a cover lends the window.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Palette {
    /// The colour that stands out; `None` when the picture is grey.
    pub accent: Option<Lab>,
    /// The colour that covers most, if any covers much: the mean of it all would be one that is not there, such as the
    /// violet between pink and blue.
    pub tone: Lab,
}

/// Hues told apart when the one that stands out is looked for.
const HUES: usize = 24;
/// Less chroma than this looks grey.
const GREY: f32 = 0.035;
/// The share of the picture that must have the colour: less is a detail, or noise of the JPEG.
const SHARE: f32 = 0.015;
/// The share that a colour must have to be one of the background. Else that is the accent too.
const AREA: f32 = 0.2;

/// What stands out in `rgba`, the pixels of a small picture.
///
/// Vivid colours count for more, and those near black or white for less: they look grey. A hue counts with
/// its neighbours, so that a colour on the border between two is not halved.
pub fn palette(rgba: &[u8]) -> Option<Palette> {
    let mut hues = [(0.0_f32, 0.0_f32, Lab { l: 0.0, a: 0.0, b: 0.0 }); HUES];
    let mut count = 0.0_f32;
    for pixel in rgba.as_chunks::<4>().0.iter().filter(|pixel| pixel[3] > 127) {
        let lab = Lab::of_linear([pixel[0], pixel[1], pixel[2]].map(|v| to_linear(f32::from(v) / 255.0)));
        count += 1.0;
        let chroma = lab.chroma();
        if chroma < GREY {
            continue;
        }
        let weight = chroma * chroma * (1.0 - (2.0 * lab.l - 1.15).abs().min(1.0)).max(0.05);
        let turn = (lab.hue() / std::f32::consts::TAU).rem_euclid(1.0);
        let (pixels, sum, mean) = &mut hues[(turn * HUES as f32) as usize % HUES];
        *pixels += 1.0;
        *sum += weight;
        let more = |have: f32, value: f32| have + value * weight;
        *mean = Lab { l: more(mean.l, lab.l), a: more(mean.a, lab.a), b: more(mean.b, lab.b) };
    }
    if count == 0.0 {
        return None;
    }
    let around = |i: usize| [(i + HUES - 1) % HUES, i, (i + 1) % HUES];
    let pixels = |i: usize| around(i).iter().map(|&i| hues[i].0).sum::<f32>();
    let weight = |i: usize| around(i).iter().map(|&i| hues[i].1).sum::<f32>();
    let most = |of: &dyn Fn(usize) -> f32| (0..HUES).max_by(|&i, &j| of(i).total_cmp(&of(j)));
    let mean = |i: usize| {
        let share = weight(i).max(f32::EPSILON);
        let part = |of: fn(Lab) -> f32| around(i).iter().map(|&i| of(hues[i].2)).sum::<f32>() / share;
        Lab { l: part(|c| c.l), a: part(|c| c.a), b: part(|c| c.b) }
    };
    let (best, largest) = (most(&weight)?, most(&pixels)?);
    let accent = (pixels(best) / count >= SHARE).then(|| mean(best));
    let tone = if pixels(largest) / count >= AREA { largest } else { best };
    Some(Palette { accent, tone: mean(tone) })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn solid(colors: &[(u32, usize)]) -> Vec<u8> {
        let pixel = |rgb: u32| [(rgb >> 16) as u8, (rgb >> 8) as u8, rgb as u8, 255];
        colors.iter().flat_map(|&(rgb, n)| pixel(rgb).repeat(n)).collect()
    }

    #[test]
    fn colours_survive_the_way_there_and_back() {
        for rgb in [0x000000, 0xffffff, 0xff0000, 0x00ff00, 0x1746a2, 0xc8e03a, 0x808080] {
            assert_eq!(Lab::of(Color::hex(rgb)).color(), Color::hex(rgb), "{rgb:06x}");
        }
        assert!((contrast(Color::hex(0), Color::hex(0xffffff)) - 21.0).abs() < 0.01);
    }

    #[test]
    fn the_accent_is_the_vivid_colour_not_the_biggest_area() {
        let found = palette(&solid(&[(0x15121f, 900), (0xe85c9c, 100)])).unwrap();
        let (accent, pink) = (found.accent.unwrap(), Lab::of(Color::hex(0xe85c9c)));
        assert!((accent.hue() - pink.hue()).abs() < 0.1, "{accent:?}");

        let found = palette(&solid(&[(0xf7a8b8, 600), (0x2f5fd0, 400)])).unwrap();
        let hues = [0x2f5fd0, 0xf7a8b8].map(|rgb| Lab::of(Color::hex(rgb)).hue());
        let found = [found.accent.unwrap(), found.tone].map(Lab::hue);
        assert!((found[0] - hues[0]).abs() < 0.1 && (found[1] - hues[1]).abs() < 0.1, "{found:?}");
    }

    #[test]
    fn grey_pictures_and_specks_have_no_accent() {
        let accent = |colors: &[(u32, usize)]| palette(&solid(colors)).unwrap().accent;
        assert_eq!(accent(&[(0x101010, 500), (0xf2f2f0, 500)]), None);
        assert_eq!(accent(&[(0x777777, 995), (0xff0000, 5)]), None);
        assert_eq!(palette(&[0; 64]), None, "nothing but transparent pixels");
    }
}
