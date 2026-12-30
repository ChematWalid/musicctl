//! The logo: the letter ط where there is little room, else with the name beside it. In the colours for a light or a
//! dark theme, and drawn from its outlines, so it is sharp at any size.

use std::sync::LazyLock;

use cpui::accesskit::Role;
use cpui::{Color, FillRule, Path, Ui};

use crate::theme::colour;

type Point = (f32, f32);

/// One step of an outline.
enum Step {
    Move(Point),
    Line(Point),
    Quad(Point, Point),
    Cubic(Point, Point, Point),
    Close,
}

/// A file of `assets/logo`.
struct Drawing {
    width: f32,
    height: f32,
    shapes: Vec<(Color, Vec<Step>)>,
}

/// For a light theme and for a dark one.
type Pair = [Drawing; 2];

static MARK: LazyLock<Pair> = LazyLock::new(|| {
    [include_str!("../../assets/logo/mark-light.svg"), include_str!("../../assets/logo/mark-dark.svg")]
        .map(read)
});
static WIDE: LazyLock<Pair> = LazyLock::new(|| {
    [include_str!("../../assets/logo/wide-light.svg"), include_str!("../../assets/logo/wide-dark.svg")]
        .map(read)
});

/// Only the letter, as large as `width` and `height` allow.
pub fn mark(ui: &mut Ui<'_>, width: f32, height: f32) {
    show(ui, &MARK, width, height);
}

/// The letter and the name.
pub fn wide_logo(ui: &mut Ui<'_>, width: f32, height: f32) {
    show(ui, &WIDE, width, height);
}

fn show(ui: &mut Ui<'_>, [light, dark]: &Pair, width: f32, height: f32) {
    let drawing = if ui.theme().is_dark() { dark } else { light };
    let scale = (width / drawing.width).min(height / drawing.height);
    let canvas = ui.canvas(drawing.width * scale, drawing.height * scale).pointer_events_none();
    canvas.aria_role(Role::Image).aria_label("Tarab").paint(|p| {
        for (color, steps) in &drawing.shapes {
            p.fill_path(&outline(steps, scale), FillRule::EvenOdd, *color);
        }
    });
}

fn outline(steps: &[Step], scale: f32) -> Path {
    let at = |(x, y): Point| (x * scale, y * scale);
    let mut path = Path::default();
    for step in steps {
        match *step {
            Step::Move(to) => path.move_to(at(to).0, at(to).1),
            Step::Line(to) => path.line_to(at(to).0, at(to).1),
            Step::Quad(by, to) => path.quad_to(at(by).0, at(by).1, at(to).0, at(to).1),
            Step::Cubic(a, b, to) => path.cubic_to(at(a).0, at(a).1, at(b).0, at(b).1, at(to).0, at(to).1),
            Step::Close => path.close(),
        };
    }
    path
}

/// Reads an SVG that has only filled outlines, as those of the logo do. The tests read all of them.
fn read(svg: &str) -> Drawing {
    let size = numbers(attribute(svg, "viewBox"));
    let shapes = svg.split("<path").skip(1).map(|path| {
        let fill = colour(attribute(path, "fill")).expect("a colour like #5A0F2A");
        (fill, steps(attribute(path, " d")))
    });
    Drawing { width: size[2], height: size[3], shapes: shapes.collect() }
}

fn attribute<'a>(text: &'a str, name: &str) -> &'a str {
    let after = text.split_once(&format!("{name}=\"")).expect("the attribute").1;
    after.split_once('"').expect("its end").0
}

fn numbers(text: &str) -> Vec<f32> {
    text.split([' ', ',']).filter(|it| !it.is_empty()).map(|it| it.parse().expect("a number")).collect()
}

/// The steps of the attribute `d`. Capital letters have places in the whole picture.
fn steps(outline: &str) -> Vec<Step> {
    let (mut steps, mut at) = (Vec::new(), (0.0, 0.0));
    let letters: Vec<usize> = outline.match_indices(char::is_alphabetic).map(|(place, _)| place).collect();
    for (number, &begin) in letters.iter().enumerate() {
        let end = letters.get(number + 1).copied().unwrap_or(outline.len());
        let (letter, n) = (&outline[begin..=begin], numbers(&outline[begin + 1..end]));
        let points: Vec<Point> = n.as_chunks::<2>().0.iter().map(|&[x, y]| (x, y)).collect();
        match letter {
            "M" => steps.extend(
                points
                    .iter()
                    .enumerate()
                    .map(|(i, &to)| if i == 0 { Step::Move(to) } else { Step::Line(to) }),
            ),
            "L" => steps.extend(points.iter().map(|&to| Step::Line(to))),
            "H" => steps.extend(n.iter().map(|&x| Step::Line((x, at.1)))),
            "V" => steps.extend(n.iter().map(|&y| Step::Line((at.0, y)))),
            "Q" => steps.extend(points.as_chunks::<2>().0.iter().map(|&[by, to]| Step::Quad(by, to))),
            "C" => steps.extend(points.as_chunks::<3>().0.iter().map(|&[a, b, to]| Step::Cubic(a, b, to))),
            "Z" => steps.push(Step::Close),
            _ => panic!("the logo has no {letter}"),
        }
        at = match steps.last() {
            Some(&(Step::Move(to) | Step::Line(to) | Step::Quad(_, to) | Step::Cubic(_, _, to))) => to,
            _ => at,
        };
    }
    steps
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_drawing_can_be_read_and_stays_inside_its_edges() {
        for (drawing, shapes) in MARK.iter().zip([1, 1]).chain(WIDE.iter().zip([4, 4])) {
            assert_eq!(drawing.shapes.len(), shapes);
            for (_, steps) in &drawing.shapes {
                assert!(
                    matches!(steps.first(), Some(Step::Move(_))) && matches!(steps.last(), Some(Step::Close))
                );
                for step in steps {
                    if let Step::Move((x, y))
                    | Step::Line((x, y))
                    | Step::Quad(_, (x, y))
                    | Step::Cubic(_, _, (x, y)) = *step
                    {
                        assert!((-1.0..=drawing.width + 1.0).contains(&x), "{x}");
                        assert!((-1.0..=drawing.height + 1.0).contains(&y), "{y}");
                    }
                }
            }
        }
    }

    #[test]
    fn lines_along_the_edges_go_on_from_the_last_point() {
        let steps = steps("M1 2H5V7L3 4 8 9Z");
        let to = |step: &Step| if let Step::Move(to) | Step::Line(to) = step { Some(*to) } else { None };
        let points: Vec<Point> = steps.iter().filter_map(to).collect();
        assert_eq!(points, [(1.0, 2.0), (5.0, 2.0), (5.0, 7.0), (3.0, 4.0), (8.0, 9.0)]);
    }
}
