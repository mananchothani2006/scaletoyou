"""Independent Guitar Transposition, Capo & Open-Shape Optimizer Engine.

Computes capo fret recommendations, direct chord translations, and the
"Easiest Playable Capo" (maximizing open guitar shapes to avoid barre chords)
matching the user's vocal shift `delta_s`.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

SHARP_NOTES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
FLAT_NOTES = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")

NOTE_TO_SEMITONE: dict[str, int] = {
    "C": 0, "B#": 0,
    "C#": 1, "Db": 1,
    "D": 2,
    "D#": 3, "Eb": 3,
    "E": 4, "Fb": 4,
    "F": 5, "E#": 5,
    "F#": 6, "Gb": 6,
    "G": 7,
    "G#": 8, "Ab": 8,
    "A": 9,
    "A#": 10, "Bb": 10,
    "B": 11, "Cb": 11,
}

# Standard easy open acoustic guitar chord shapes (no full barre required)
EASY_OPEN_CHORDS: frozenset[str] = frozenset({
    "C", "A", "G", "E", "D",
    "Am", "Em", "Dm",
    "C7", "A7", "G7", "E7", "D7", "B7",
    "Am7", "Em7", "Dm7",
    "Cmaj7", "Amaj7", "Gmaj7", "Emaj7", "Dmaj7", "Fmaj7",
    "Dsus2", "Dsus4", "Asus2", "Asus4", "Esus4", "Cadd9", "Gadd9",
})

CHORD_RE = re.compile(
    r"^(?P<root>[A-G][#b]?)(?P<quality>[^/\s]*)(?:/(?P<bass>[A-G][#b]?))?$"
)


@dataclass(frozen=True)
class TuningPreset:
    id: str
    name: str
    strings: str
    offset_semitones: int  # relative to Standard E (0)


TUNING_PRESETS: dict[str, TuningPreset] = {
    "standard_e": TuningPreset(
        id="standard_e",
        name="Standard E",
        strings="E A D G B E",
        offset_semitones=0,
    ),
    "half_step_down": TuningPreset(
        id="half_step_down",
        name="Half-Step Down (Eb)",
        strings="Eb Ab Db Gb Bb Eb",
        offset_semitones=-1,
    ),
    "d_standard": TuningPreset(
        id="d_standard",
        name="Whole-Step Down (D-Standard)",
        strings="D G C F A D",
        offset_semitones=-2,
    ),
    "drop_d": TuningPreset(
        id="drop_d",
        name="Drop D",
        strings="D A D G B E",
        offset_semitones=0,
    ),
    "c_sharp_standard": TuningPreset(
        id="c_sharp_standard",
        name="C# Standard",
        strings="C# F# B E G# C#",
        offset_semitones=-3,
    ),
}


def transpose_note(note: str, semitones: int, *, prefer_flats: bool = False) -> str:
    """Transpose a single pitch class (e.g. 'F#', 'Bb') by `semitones`."""
    if note not in NOTE_TO_SEMITONE:
        raise ValueError(f"Unrecognized note name: {note!r}")
    pc = (NOTE_TO_SEMITONE[note] + semitones) % 12
    table = FLAT_NOTES if prefer_flats else SHARP_NOTES
    return table[pc]


def transpose_chord(
    chord: str,
    semitones: int,
    *,
    prefer_flats: bool | None = None,
) -> str:
    """Transpose a chord symbol (including slash chords like 'G/B' -> 'E/G#')."""
    cleaned = chord.strip()
    m = CHORD_RE.match(cleaned)
    if not m:
        return cleaned

    root = m.group("root")
    quality = m.group("quality") or ""
    bass = m.group("bass")

    if prefer_flats is None:
        target_pc = (NOTE_TO_SEMITONE[root] + semitones) % 12
        use_flats = ("b" in root) or (target_pc in {10, 3} and "#" not in root)
    else:
        use_flats = prefer_flats

    new_root = transpose_note(root, semitones, prefer_flats=use_flats)
    if bass:
        new_bass = transpose_note(bass, semitones, prefer_flats=use_flats)
        return f"{new_root}{quality}/{new_bass}"
    return f"{new_root}{quality}"


def is_easy_open_chord(chord: str) -> bool:
    """Return True if the chord (ignoring optional slash bass) is an easy open shape."""
    base = chord.strip().split("/")[0]
    return base in EASY_OPEN_CHORDS


def find_easiest_capo_voicing(
    chords: list[str],
    *,
    int_delta: int,
    tuning_offset: int,
    max_capo: int = 7,
    prefer_flats: bool | None = None,
) -> dict[str, Any]:
    """Search capo frets 0..max_capo to maximize easy open acoustic guitar shapes."""
    cleaned = [c.strip() for c in chords if c.strip()]
    if not cleaned:
        return {
            "capo_fret": 0,
            "shape_shift": 0,
            "open_chord_count": 0,
            "total_chords": 0,
            "open_ratio": 0.0,
            "summary": "Add or detect chords to optimize capo shapes.",
            "chord_chart": [],
        }

    # Sounding shift relative to original recording (what your ear hears)
    sounding_shift = int_delta - tuning_offset

    best_score = -1e9
    best_result: dict[str, Any] | None = None

    for fret in range(0, max_capo + 1):
        # Playing `shape` at capo `fret` sounds as `shape + fret + tuning_offset`.
        # We want `shape + fret + tuning_offset == orig + int_delta`
        # => `shape == orig + (int_delta - tuning_offset - fret)`.
        shape_shift = ((sounding_shift - fret + 6) % 12) - 6

        rows: list[dict[str, Any]] = []
        open_count = 0
        for orig in cleaned:
            sounding = transpose_chord(orig, sounding_shift, prefer_flats=prefer_flats)
            shape = transpose_chord(orig, shape_shift, prefer_flats=prefer_flats)
            is_open = is_easy_open_chord(shape)
            if is_open:
                open_count += 1
            rows.append(
                {
                    "original": orig,
                    "sounding": sounding,
                    "shape": shape,
                    "is_open": is_open,
                }
            )

        # Score: strongly favor open shapes, with a tiny penalty for higher capo frets
        score = open_count * 10.0 - fret * 0.35
        if score > best_score:
            best_score = score
            open_ratio = round(open_count / len(cleaned), 3)
            shapes_preview = ", ".join(r["shape"] for r in rows[:6])
            capo_label = f"Capo Fret {fret}" if fret > 0 else "No Capo"
            best_result = {
                "capo_fret": fret,
                "shape_shift": shape_shift,
                "open_chord_count": open_count,
                "total_chords": len(cleaned),
                "open_ratio": open_ratio,
                "summary": (
                    f"{capo_label} → play {shapes_preview} "
                    f"({open_count}/{len(cleaned)} easy open shapes)"
                ),
                "chord_chart": rows,
            }

    assert best_result is not None
    return best_result


@dataclass(frozen=True)
class GuitarTranspositionPlan:
    delta_s: int
    tuning: dict[str, Any]
    capo_fret_for_original_shapes: int
    no_capo_chord_shift: int
    recommended_mode: str  # "capo" | "no_capo_transpose" | "original"
    recommendation_summary: str
    chord_chart: list[dict[str, str]]
    easiest_capo: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_guitar_transposition(
    delta_s: float,
    *,
    tuning_id: str = "standard_e",
    chords: list[str] | None = None,
    max_comfortable_capo: int = 7,
    prefer_flats: bool | None = None,
) -> GuitarTranspositionPlan:
    """Compute capo fret recommendation, direct chord chart, and easiest open-shape capo."""
    if tuning_id not in TUNING_PRESETS:
        valid = ", ".join(TUNING_PRESETS.keys())
        raise ValueError(f"Unknown tuning_id {tuning_id!r}. Valid presets: {valid}")

    tuning = TUNING_PRESETS[tuning_id]
    int_delta = int(round(delta_s))

    raw_shift = int_delta - tuning.offset_semitones
    no_capo_shift = ((raw_shift + 6) % 12) - 6
    capo_fret = raw_shift % 12

    if capo_fret == 0:
        recommended_mode = "original"
        recommendation_summary = (
            f"No Capo needed on {tuning.name} — play original chord shapes directly."
        )
    elif capo_fret <= max_comfortable_capo:
        recommended_mode = "capo"
        recommendation_summary = (
            f"Capo Fret {capo_fret} (original shapes) on {tuning.name}, "
            f"or No Capo + transpose chords by {no_capo_shift:+d} semitones."
        )
    else:
        recommended_mode = "no_capo_transpose"
        recommendation_summary = (
            f"No Capo + transpose chords by {no_capo_shift:+d} semitones on {tuning.name} "
            f"(Capo Fret {capo_fret} is high on the neck)."
        )

    input_chords = chords if chords is not None else ["C", "G", "Am", "F"]
    chord_chart = [
        {
            "original": c.strip(),
            "transposed": transpose_chord(c, no_capo_shift, prefer_flats=prefer_flats),
        }
        for c in input_chords
        if c.strip()
    ]

    easiest_capo = find_easiest_capo_voicing(
        input_chords,
        int_delta=int_delta,
        tuning_offset=tuning.offset_semitones,
        max_capo=max_comfortable_capo,
        prefer_flats=prefer_flats,
    )

    return GuitarTranspositionPlan(
        delta_s=int_delta,
        tuning=asdict(tuning),
        capo_fret_for_original_shapes=capo_fret,
        no_capo_chord_shift=no_capo_shift,
        recommended_mode=recommended_mode,
        recommendation_summary=recommendation_summary,
        chord_chart=chord_chart,
        easiest_capo=easiest_capo,
    )


def list_tuning_presets() -> list[dict[str, Any]]:
    return [asdict(t) for t in TUNING_PRESETS.values()]
