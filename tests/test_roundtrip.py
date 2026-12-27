# SPDX-License-Identifier: GPL-3.0-or-later
"""Imports every .ldo file into Blender, exports it again and scores how much of the file survived.

Fast run: only the characteristic subset. With --full: all unmodified game files.
A test fails if the file no longer imports/exports, or if a score drops below the baseline of this Blender version.
"""
import io, os

import pytest

import characteristic
import ldo_compare
from test_tools import file_params, read_ldo, table, ldo, import_ldo, export_ldo

COLUMNS = ["Status", "Header", "Materials", "Hierarchy", "Geometry", "Other", "Total", "vs. baseline", "Why (subset)", "Differences"]
DESCRIPTION = ("Import, export, then compare the re-read export with the original. Scores are the share of matching items per area: "
			   "header (name, versions), materials (all fields), hierarchy (node names and matrices), "
			   "geometry (vertices, normals, UVs, colors, triangles), other (flags, vertex formats, bounds).")

def pytest_generate_tests(metafunc):
	if "ldo_file" in metafunc.fixturenames:
		only = None if metafunc.config.getoption("--full") else characteristic.load_subset()
		metafunc.parametrize("game_name, ldo_file", file_params(".ldo", only=only))

def roundtrip(game_name, path):
	"""Returns (status, original bytes, original object, re-read export or None)"""
	data, original = read_ldo(game_name, path)
	try:
		collection = import_ldo.LDOImport(original).add_to_scene("")
	except Exception as e:
		return f"import error: {type(e).__name__}: {e}", data, original, None
	try:
		exported = export_ldo.LDOExport.from_scene(collection, original.is_old_version())
		out = io.BytesIO()
		ldo.write(out, exported)
	except Exception as e:
		return f"export error: {type(e).__name__}: {e}", data, original, None
	out = out.getvalue()
	reread = ldo.read(io.BytesIO(out), original.object_name) # Also checks that the writer and reader agree
	return ("identical" if out == data else "ok"), data, original, reread

def test_roundtrip(game_name, ldo_file):
	key = f"{game_name}/{ldo_file}"
	report = table("roundtrip", COLUMNS, DESCRIPTION)
	why = characteristic.load_subset().get(game_name, {}).get(ldo_file)

	status, data, original, reread = roundtrip(game_name, ldo_file)
	if reread is not None:
		comparison = ldo_compare.compare(original, reread)
		scores = comparison.scores
		diffs = comparison.diffs
	else:
		scores = dict.fromkeys(ldo_compare.AREAS + ("total",), 0.0)
		diffs = []
	if status == "identical":
		scores = dict.fromkeys(scores, 1.0)

	baseline = (report.baseline() or {}).get(key)
	delta = ""
	if baseline and "scores" in baseline:
		delta = f"{(scores['total'] - baseline['scores']['total']) * 100:+.1f}"
	perfect = "error" not in status and scores["total"] >= 1.0
	report.add(key, perfect, status=status, scores=scores,
			   **{"Status": status.split(":")[0], "Header": scores["header"], "Materials": scores["materials"],
				  "Hierarchy": scores["hierarchy"], "Geometry": scores["geometry"], "Other": scores["other"],
				  "Total": scores["total"], "vs. baseline": delta, "Why (subset)": why or "",
				  "Differences": [status] if "error" in status else diffs[:5]})

	if "error" in status:
		if baseline and baseline.get("status") == status:
			pytest.xfail("known: " + status)
		pytest.fail(status)
	if baseline and "scores" in baseline:
		dropped = [f"{area} {baseline['scores'][area] * 100:.1f}% -> {scores[area] * 100:.1f}%"
				   for area in scores if scores[area] < baseline["scores"].get(area, 0.0) - 1e-9]
		assert not dropped, "Scores dropped below the baseline: " + ", ".join(dropped) + "\n" + "\n".join(diffs[:10])
