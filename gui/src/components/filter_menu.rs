//! The button "Filter", with menus for what to leave in a list.

use cpui::{IconName, Ui};

use super::own_keys::take_keys;
use crate::nav::Command;
use crate::state::filter::{ADDED, Choice, Facets, Filter, PLAYS, decade_name};
use crate::theme::{grown, size, space};

/// Changes `filter`, for songs that have `facets`. Returns whether it is to be used now.
pub fn filter_menu(ui: &mut Ui<'_>, facets: &Facets, filter: &mut Filter) -> bool {
    let name = match filter.count() {
        0 => "Filter".to_owned(),
        count => format!("Filter · {count}"),
    };
    let button = ui.button(name).icon(IconName::Filter).outline().response();
    let width = grown(&ui.theme(), size::FILTER_MENU);
    let menu = ui.popover(&button).w(width);
    menu.children(|ui| {
        take_keys();
        ui.column().w_fill().gap(space::MEDIUM).children(|ui| {
            let mut changed = facet_menus(ui, facets, filter);
            changed |= menu_of(ui, "Plays", "Any number of plays", &PLAYS, &mut filter.plays);
            changed |= menu_of(ui, "Added", "Added at any time", &ADDED, &mut filter.added);
            changed |= ui.checkbox(&mut filter.in_no_playlist, "In no playlist").changed();
            changed |= text(ui, filter);
            if ui
                .button("Clear all")
                .ghost()
                .disabled(filter.count() == 0 && filter.typed.is_none())
                .clicked()
            {
                *filter = Filter::default();
                changed = true;
            }
            changed
        })
    })
    .unwrap_or(false)
}

/// The menus of what the songs have.
fn facet_menus(ui: &mut Ui<'_>, facets: &Facets, filter: &mut Filter) -> bool {
    let genres: Vec<_> = facets.genres.iter().map(|genre| (genre.clone(), genre.clone())).collect();
    let decades: Vec<_> = facets.decades.iter().map(|&from| (from, decade_name(from))).collect();
    let genre = select(ui, "Genre", "Any genre", genres, &mut filter.genre);
    select(ui, "Year", "Any year", decades, &mut filter.decade) || genre
}

fn menu_of(ui: &mut Ui<'_>, label: &str, any: &str, choices: &[Choice], chosen: &mut Option<Choice>) -> bool {
    let options = choices.iter().map(|&choice| (choice, choice.name.to_owned())).collect();
    select(ui, label, any, options, chosen)
}

/// A menu of `options`, the first of which, `any`, leaves everything in the list.
fn select<V: Clone + PartialEq>(
    ui: &mut Ui<'_>,
    label: &str,
    any: &str,
    options: Vec<(V, String)>,
    chosen: &mut Option<V>,
) -> bool {
    let mut all = vec![(None, any.to_owned())];
    all.extend(options.into_iter().map(|(value, name)| (Some(value), name)));
    ui.select(chosen, &all).aria_label(label).w_fill().changed()
}

/// The field for a filter in words of musicctl, which is used on Enter.
fn text(ui: &mut Ui<'_>, filter: &mut Filter) -> bool {
    let about = "A word, or for example genre:rap plays>3. Press Enter to use it.";
    let mut typed = filter.typed.clone().unwrap_or_else(|| filter.text.clone());
    ui.field("Your own filter").description(about).children(|ui| {
        let field = ui.text_input(&mut typed).aria_label("Filter").clearable().w_fill().response();
        if ui.button("Show all words").ghost().small().clicked() {
            ui.trigger(Command::QueryWords);
        }
        let done = field.submitted() || (field.changed() && typed.is_empty());
        filter.typed = (typed != filter.text).then_some(typed);
        if done {
            filter.use_typed();
        }
        done
    })
}
