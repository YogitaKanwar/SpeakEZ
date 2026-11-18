"""Compare two SpeakEZ interview rating sheets."""
from __future__ import annotations

import argparse
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd
from scipy.stats import pearsonr, spearmanr

RATING_COLUMNS = ["fluency", "vocal_delivery", "body_language", "overall"]


def _read_xlsx(path: Path) -> pd.DataFrame:
    """Read the kit's simple rating workbook without requiring openpyxl."""
    try:
        return pd.read_excel(path, engine="openpyxl")
    except ImportError:
        pass
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path) as workbook:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in workbook.namelist():
            root = ET.fromstring(workbook.read("xl/sharedStrings.xml"))
            shared = ["".join(node.itertext()) for node in root.findall("m:si", ns)]
        root = ET.fromstring(workbook.read("xl/worksheets/sheet1.xml"))
    rows = []
    for row in root.findall(".//m:row", ns):
        values: dict[int, object] = {}
        for cell in row.findall("m:c", ns):
            letters = "".join(char for char in cell.attrib.get("r", "") if char.isalpha())
            col = 0
            for char in letters:
                col = col * 26 + ord(char.upper()) - ord("A") + 1
            value = cell.find("m:v", ns)
            text = value.text if value is not None else ""
            if cell.attrib.get("t") == "s" and text:
                text = shared[int(text)]
            values[col - 1] = text
        rows.append([values.get(index, "") for index in range(max(values, default=-1) + 1)])
    return pd.DataFrame(rows[1:], columns=rows[0]) if rows else pd.DataFrame()


def compare_ratings(first_path: Path, second_path: Path) -> tuple[pd.DataFrame, dict, list[dict]]:
    """Merge ratings by clip_id and compute pairwise agreement statistics."""
    first = _read_xlsx(first_path) if first_path.suffix.lower() == ".xlsx" else pd.read_csv(first_path, dtype={"clip_id": str})
    second = pd.read_csv(second_path, dtype={"clip_id": str})
    required = {"clip_id", *RATING_COLUMNS}
    for label, frame in (("first", first), ("second", second)):
        missing = required - set(frame.columns)
        if missing:
            raise ValueError(f"{label} sheet is missing columns: {sorted(missing)}")
        if frame["clip_id"].duplicated().any():
            raise ValueError(f"{label} sheet has duplicate clip_id values")
    # The B sheet stores its overall as the sum of the three rubric columns.
    if {"fluency", "vocal_delivery", "body_language", "overall"}.issubset(second.columns):
        total = pd.to_numeric(second["overall"], errors="coerce").astype(float)
        second["overall"] = total
        component_sum = sum(pd.to_numeric(second[name], errors="coerce") for name in ("fluency", "vocal_delivery", "body_language"))
        sum_style = total.gt(5) & total.eq(component_sum)
        second.loc[sum_style, "overall"] = total.loc[sum_style] / 3.0
    for frame in (first, second):
        frame["clip_id"] = frame["clip_id"].astype(str)
        for column in RATING_COLUMNS:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    merged = first.merge(second, on="clip_id", how="inner", suffixes=("_a", "_b"), validate="one_to_one")
    stats: dict[str, dict] = {}
    disagreements: list[dict] = []
    for column in RATING_COLUMNS:
        paired = merged[[f"{column}_a", f"{column}_b"]].apply(pd.to_numeric, errors="coerce").dropna()
        x, y = paired.iloc[:, 0], paired.iloc[:, 1]
        if len(paired) >= 2 and x.nunique() > 1 and y.nunique() > 1:
            pearson = float(pearsonr(x, y).statistic)
            spearman = float(spearmanr(x, y).statistic)
        else:
            pearson = spearman = float("nan")
        stats[column] = {"n": len(paired), "pearson": pearson, "spearman": spearman}
        diffs = (merged[f"{column}_a"] - merged[f"{column}_b"]).abs()
        for idx in merged.index[diffs >= 2]:
            disagreements.append({
                "clip_id": merged.at[idx, "clip_id"],
                "column": column,
                "person_a": merged.at[idx, f"{column}_a"],
                "person_b": merged.at[idx, f"{column}_b"],
                "difference": int(diffs.at[idx]),
            })
    return merged, stats, disagreements


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    here = Path(__file__).resolve().parent
    parser.add_argument("first", nargs="?", type=Path, default=here / "ratings_person_a.xlsx")
    parser.add_argument("second", nargs="?", type=Path, default=here / "ratings_person_b.csv")
    args = parser.parse_args()
    merged, stats, disagreements = compare_ratings(args.first, args.second)
    print(f"Matched clips: {len(merged)}")
    print("Agreement by column (only clips rated by both are included):")
    for column, values in stats.items():
        print(f"  {column}: n={values['n']}, Pearson={values['pearson']:.3f}, Spearman={values['spearman']:.3f}")
    print("Clips with a difference of 2 or more:")
    if disagreements:
        for row in disagreements:
            print(f"  {row['clip_id']} {row['column']}: {row['person_a']} vs {row['person_b']} (difference {row['difference']})")
    else:
        print("  none")


if __name__ == "__main__":
    main()
