"""Write `miniapp/exercises.json` from the exercise table (DESIGN_exercise_table.md §8).

The page shows and searches an exercise's words and sends its key, so it needs both for every
class the CLI knows. Run it from the repository root after editing
`stamind/strength/exercises.tsv`:

    venv/bin/python miniapp/build_exercises.py

`tests/test_miniapp.py` fails when the file and the table disagree.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stamind.strength import vocabulary  # noqa: E402 — after the repository root is on the path

OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exercises.json")


def rows():
    """Every class as the page reads it: its key, its words, its pattern, its gear, whether
    it is bodyweight, the mark of its body region when it has one (DESIGN_exercise_table.md
    §3.9), the Free Exercise DB id of its photos when it has one, a mark when it is done one
    side at a time, the names people use for it when it has some, its words respelled
    when they say "one arm" or "single arm", "one leg" or "single leg", and its groups under
    By movement (`mv`) and By muscle (`mu`), which the 🕘 sheet and Replace read
    (DESIGN_strength_progress.md §8)."""
    listed = []
    for exercise in vocabulary.all_exercises():
        groups = vocabulary.groups(exercise.key)
        row = {
            "k": exercise.key, "w": exercise.words, "p": exercise.pattern,
            "g": ", ".join(exercise.gear), "b": exercise.bodyweight,
            "mv": groups["movement"], "mu": groups["muscle"],
        }
        mark = vocabulary.region_mark(exercise.key)
        if mark:
            row["r"] = mark
        if exercise.photos:
            row["f"] = exercise.photos
        if exercise.per_side:
            row["o"] = True
        if exercise.also:
            row["a"] = ", ".join(exercise.also_words)
        other = vocabulary.respelled(exercise.words)
        if other != exercise.words:
            row["t"] = other
        listed.append(row)
    return listed


def text() -> str:
    """The file's exact contents, so the test can compare without rewriting it. One exercise
    per line, so a diff shows the rows that changed."""
    lines = (json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows())
    return "[\n" + ",\n".join(lines) + "\n]\n"


def main():
    written = text()
    with open(OUT_PATH, "w", encoding="utf-8") as out:
        out.write(written)
    print(f"{OUT_PATH}: {len(rows())} exercises, {len(written.encode('utf-8'))} bytes")


if __name__ == "__main__":
    main()
