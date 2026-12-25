//! Every page with a font whose letters are much wider than usual: words have room, and nothing covers another.

use cpui::{Font, FontSet, FontSystem, Rect};
use cpui_test::Element;

use super::features::answer;
use super::gallery::full_window_with;
use super::*;

/// What is pressed or typed in. None of them lies on another one, unless one is a part of the other.
const CONTROLS: [Role; 9] = [
    Role::Button,
    Role::Tab,
    Role::ComboBox,
    Role::TextInput,
    Role::Switch,
    Role::CheckBox,
    Role::RadioButton,
    Role::SpinButton,
    Role::ColumnHeader,
];
/// What has words that nobody can look up elsewhere when they are cut.
const NAMED: [Role; 4] = [Role::Button, Role::Tab, Role::ColumnHeader, Role::Link];
/// As high as this nothing has to be scrolled, so that only what is seen together is compared.
const SIZES: [((u32, u32), f32); 3] = [((1200, 4000), 1.0), ((900, 4000), 1.0), ((1200, 4000), 1.6)];
/// Edges may touch.
const TOUCH: f32 = 2.0;

/// The fixed-width font of CPUI's tests: its letters are as wide as those of the widest fonts for texts.
fn wide() -> FontSet {
    let mut fonts = theme::fonts(&crate::fonts::Fonts::default());
    let own = cpui_test::fonts().mono;
    fonts.ui.splice(..0, own.iter().cloned());
    fonts.stacks[0].fonts.splice(..0, own);
    fonts
}

fn has(outer: Rect, inner: Rect) -> bool {
    inner.x >= outer.x - TOUCH
        && inner.y >= outer.y - TOUCH
        && inner.right() <= outer.right() + TOUCH
        && inner.bottom() <= outer.bottom() + TOUCH
}

fn cover_each_other(a: Rect, b: Rect) -> bool {
    let along = |from: f32, to: f32| to - from > TOUCH;
    along(a.x.max(b.x), a.right().min(b.right()))
        && along(a.y.max(b.y), a.bottom().min(b.bottom()))
        && !has(a, b)
        && !has(b, a)
}

/// The words that are drawn in `it`, if they are its name.
fn drawn<'a>(it: &'a Element, labels: &[Element]) -> Option<&'a str> {
    let name = it.name()?;
    let own = |label: &&Element| label.name() == Some(name) && has(it.rect(), label.rect());
    labels.iter().any(|label| own(&label)).then_some(name)
}

/// What is wrong with the page as it is now. A shelf goes on past the edge, with cards that are higher than a cover.
fn faults(harness: &Harness<Gui>, fonts: &FontSystem) -> Vec<String> {
    let (width, small) = (harness.app.window.state.size.0, harness.ctx.theme().font_size_sm);
    let seen =
        |role: &Role| harness.all(*role).into_iter().filter(|it| it.rect().w > 0.0 && it.rect().h > 0.0);
    let controls: Vec<_> = CONTROLS.iter().flat_map(seen).collect();
    let labels: Vec<_> = seen(&Role::Label).collect();
    let mut found = Vec::new();
    for (place, one) in controls.iter().enumerate() {
        let (name, rect) = (one.name().unwrap_or_default(), one.rect());
        if rect.right() > width + TOUCH && rect.h < size::COVER_SHELF {
            found.push(format!("“{name}” reaches past the edge: {rect:?}"));
        }
        for other in &controls[place + 1..] {
            if cover_each_other(rect, other.rect()) {
                let with = other.name().unwrap_or_default();
                found.push(format!("“{name}” and “{with}” cover each other: {rect:?} {:?}", other.rect()));
            }
        }
        if NAMED.contains(&one.node.role())
            && let Some(words) = drawn(one, &labels)
            && fonts.measure(Font::ui(small), words) > rect.w + TOUCH
        {
            found.push(format!("“{words}” is cut: {rect:?}"));
        }
    }
    found
}

/// Goes through all pages with all of their tabs and the groups of the settings; `look` sees each.
pub fn walk(harness: &mut Harness<Gui>, mut look: impl FnMut(&mut Harness<Gui>, String)) {
    let rest = |harness: &mut Harness<Gui>| {
        wait(harness, |gui| !gui.shared.covers.is_loading() && !gui.shared.editing);
        harness.leave();
        harness.advance(Duration::from_secs(1));
    };
    for page in Page::ALL {
        if page == Page::Year {
            harness.app.model.open_year(None);
        }
        harness.app.page = page;
        rest(harness);
        look(harness, format!("{page:?}"));
        let tabs: Vec<_> =
            harness.all(Role::Tab).iter().filter_map(|it| it.name().map(str::to_owned)).collect();
        for tab in tabs.iter().skip(1) {
            harness.click(Role::Tab, tab);
            rest(harness);
            look(harness, format!("{page:?}-{tab}"));
        }
    }
    harness.app.page = Page::Settings;
    let groups = harness.app.shared.options.value.as_ref().map(|it| it.groups.clone()).unwrap_or_default();
    for group in groups {
        harness.app.model.settings.shown.group.clone_from(&group.name);
        rest(harness);
        look(harness, format!("Settings-{}", group.name));
    }
}

#[test]
fn every_page_has_room_for_a_wide_font() {
    let fonts = wide();
    let measures = FontSystem::new(&fonts).unwrap();
    let setup = usual().fonts(fonts);
    let (client, mut harness) = full_window_with(setup);
    let mut few: Value = serde_json::from_str(THEMES).unwrap();
    few["themes"].as_array_mut().unwrap().truncate(4);
    answer(&client, "theme list", few);
    harness.app.model.themes.list.reload();
    let mut found = Vec::new();
    for (size, scale) in SIZES {
        harness.resize(size.0, size.1);
        harness.ctx.set_system_text_scale(scale);
        walk(&mut harness, |harness, page| {
            let here = faults(harness, &measures);
            found.extend(here.into_iter().map(|it| format!("{page} {size:?} ×{scale}: {it}")));
        });
    }
    assert!(found.is_empty(), "{} faults:\n{}", found.len(), found.join("\n"));
}
