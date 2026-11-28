"""Playlist formats: round trips and real-world variants."""

from __future__ import annotations

import pytest

from musicctl.formats import FORMATS, TrackRef

SAMPLE = [
    TrackRef(
        location="/music/Tracks/Chase Atlantic - Swim.mp3",
        title="Swim",
        artist="Chase Atlantic",
        duration=232,
    ),
    TrackRef(
        location="../Tracks/Ásgeir - Torrent (édit).mp3", title="Torrent (édit)", artist="Ásgeir", duration=0
    ),
]


@pytest.mark.parametrize("name", ["m3u8", "pls", "xspf", "jspf", "csv"])
def test_round_trip_keeps_location_artist_title_duration(name: str) -> None:
    fmt = FORMATS.get(name)
    parsed = fmt.parse(fmt.render("My Mix", SAMPLE))
    assert [(t.location, t.artist, t.title, t.duration) for t in parsed] == [
        (t.location, t.artist, t.title, t.duration) for t in SAMPLE
    ]


def test_exportify_csv() -> None:
    text = (
        "﻿Track URI,Track Name,Artist Name(s),Album Name,Duration (ms)\n"
        "spotify:track:4uLU6hMCjMI75M1A2tKUQC,Never Gonna Give You Up,Rick Astley,Whenever,213573\n"
    )
    [ref] = FORMATS.get("csv").parse(text)
    assert ref == TrackRef(
        location="https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC",
        title="Never Gonna Give You Up",
        artist="Rick Astley",
        album="Whenever",
        duration=213,
    )


def test_tunemymusic_csv_with_semicolon_artists() -> None:
    text = "Track name,Artist name,Album,Playlist name,Type,ISRC\nSwim,Chase Atlantic;Ezikiel,Beauty,Mix,Playlist,X\n"
    [ref] = FORMATS.get("csv").parse(text)
    assert (ref.title, ref.artist, ref.album, ref.location) == (
        "Swim",
        "Chase Atlantic, Ezikiel",
        "Beauty",
        "",
    )


def test_vlc_xspf_with_file_uris() -> None:
    text = """<?xml version="1.0" encoding="UTF-8"?>
<playlist xmlns="http://xspf.org/ns/0/" xmlns:vlc="http://www.videolan.org/vlc/playlist/ns/0/" version="1">
  <title>Playlist</title>
  <trackList>
    <track><location>file:///home/me/Music/A%20B%20-%20C%20%23.mp3</location><duration>61500</duration>
      <extension application="http://www.videolan.org/vlc/playlist/0"><vlc:id>0</vlc:id></extension></track>
  </trackList>
</playlist>"""
    [ref] = FORMATS.get("xspf").parse(text)
    assert (ref.location, ref.duration, ref.label) == ("/home/me/Music/A B - C #.mp3", 61, "A B - C #")


def test_plain_m3u_without_extinf() -> None:
    refs = FORMATS.get("m3u8").parse("song one.mp3\n# comment\nsub/Artist - Two.flac\n")
    assert [(r.location, r.artist, r.title) for r in refs] == [
        ("song one.mp3", "", "song one"),
        ("sub/Artist - Two.flac", "Artist", "Two"),
    ]


def test_pls_orders_by_index_and_tolerates_missing_titles() -> None:
    text = "[playlist]\nFile2=b.mp3\nFile1=a.mp3\nTitle1=X - A\nLength1=-1\nNumberOfEntries=2\n"
    refs = FORMATS.get("pls").parse(text)
    assert [(r.location, r.label, r.duration) for r in refs] == [("a.mp3", "X - A", 0), ("b.mp3", "b", 0)]
