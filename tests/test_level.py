# SPDX-License-Identifier: GPL-3.0-or-later
"""Imports each Steam level with its lightmap, exports the level again and compares the placed objects.

Only the Steam levels: the importer does not support the original release's .rws descriptors.
A test fails if a level no longer imports/exports, or if a value drops below the baseline of this Blender version.
"""
import os, re

import bpy
import numpy as np
import pytest

from test_tools import game, table, import_ldl, import_level, export_level, utils

COLUMNS = ["Status", "Objects", "Lightmapped meshes", "vs. baseline", "Differences"]
DESCRIPTION = ("Objects: share of the placed objects of the original .ini that the export contains with the same file, "
			   "position and directions. Attached pieces have no position and must follow the same object instead. Lightmapped meshes: meshes that received a 'lightmap' UV map from the .ldl file.")
TOLERANCE = 1e-3

def level_params():
	data = game("steam")
	if data is None:
		return [pytest.param(None, marks=pytest.mark.skip(reason="No path configured for the steam game files"))]
	levels = sorted(p for p in data.paths.values() if re.fullmatch(r"bin/levels/[^/]+\.ini", p.lower())
					and p[:-4].lower() + ".dam" in data.paths)
	return [pytest.param(p, id=os.path.basename(p)) for p in levels]

def read_entries(path):
	"""[(section, numbers of Position, DirectionAT, DirectionUp, previous section)] of a level .ini.
	The numbers are None for a piece without Position, which the game attaches to the previous piece"""
	entries, section, previous, values = [], None, None, {}
	def push():
		if section is None:
			return
		numbers = None
		if {"Position", "DirectionAT", "DirectionUp"} <= values.keys():
			numbers = np.array(values["Position"] + values["DirectionAT"] + values["DirectionUp"])
		entries.append((section.lower(), numbers, previous and previous.lower()))
	for line in import_level.read_lines(path):
		line = line.strip()
		if line.startswith("["):
			push()
			previous, section, values = section, line[1:line.rfind("]")], {}
		elif "=" in line and section is not None:
			key, value = (s.strip() for s in line.split("=", 1))
			if key in ("Position", "DirectionAT", "DirectionUp"):
				values[key] = [float(v) for v in value.split(",")]
	push()
	return entries

def same_entry(entry, other):
	"""Attached pieces must follow the same object, all others must have the same position and directions"""
	section, numbers, previous = entry
	other_section, other_numbers, other_previous = other
	if section != other_section or (numbers is None) != (other_numbers is None):
		return False
	if numbers is None:
		return previous == other_previous
	return np.allclose(other_numbers, numbers, atol=TOLERANCE * max(1.0, np.abs(numbers).max()))

def compare_entries(original, exported):
	unused = list(exported)
	matched, diffs = 0, []
	for entry in original:
		match = next((i for i, other in enumerate(unused) if same_entry(entry, other)), None)
		if match is None:
			if len(diffs) < 5:
				section, numbers, previous = entry
				place = f"attached to [{previous}]" if numbers is None else f"at {numbers[:3].round(3).tolist()}"
				diffs.append(f"[{section}] {place} missing or moved")
			continue
		matched += 1
		unused.pop(match)
	diffs += [f"[{section}] is extra" for section, _, _ in unused[:5]]
	total = len(original) + len(unused)
	return (matched / total if total else 1.0), diffs

@pytest.mark.parametrize("moved, positions", [(None, [True, False, False]), (0, [True, True, False]), (1, [True, True, True]), (2, [True, False, True])])
def test_attached_pieces(tmp_path, moved, positions):
	"""Attached pieces are written without Position, unless they no longer sit at the end of the previous piece"""
	root, instances, library = (bpy.data.collections.new("Track" + suffix) for suffix in ("", "_instances", "_library"))
	root.children.link(instances)
	bpy.context.scene.collection.children.link(root)
	pieces, previous_out = [], None
	for i in range(3):
		piece = bpy.data.objects.new("rail.ini_instance", None)
		piece.instance_type, piece.instance_collection = "COLLECTION", library
		dummy = bpy.data.objects.new("DUMMY_OUT", None)
		dummy.parent = piece
		dummy.location, dummy.rotation_euler = (0.0, 100.0, 10.0), (0.1, 0.0, 0.5)
		instances.objects.link(piece)
		instances.objects.link(dummy)
		if previous_out is not None:
			piece.matrix_world = previous_out
			piece[utils.TRACKPART_ATTACHED_PROPERTY] = True
		bpy.context.view_layer.update()
		previous_out = dummy.matrix_world.copy()
		pieces.append(piece)
	if moved is not None:
		pieces[moved].location.x += 5.0
		bpy.context.view_layer.update()
	path = tmp_path / "Track.ini"
	export_level.export_level_file(str(path), root)
	assert [numbers is not None for _, numbers, _ in read_entries(path)] == positions

@pytest.mark.slow
@pytest.mark.parametrize("level", level_params())
def test_level(level, tmp_path):
	data = game("steam")
	report = table("levels", COLUMNS, DESCRIPTION)
	folder = data.folder()
	ini = str(folder / level)
	name = os.path.splitext(os.path.basename(level))[0]
	baseline = (report.baseline() or {}).get(name)

	status, score, lightmapped, diffs = "ok", 0.0, 0, []
	try:
		collection = import_level.import_level_file(ini, str(tmp_path))
	except Exception as e:
		status = f"import error: {type(e).__name__}: {e}"
	else:
		try:
			out = str(tmp_path / (name + ".ini"))
			export_level.export_level_file(out, collection)
			score, diffs = compare_entries(read_entries(ini), read_entries(out))
		except Exception as e:
			status = f"export error: {type(e).__name__}: {e}"
		ldl_path = folder / "Gfx" / "Lightmaps" / (name + ".ldl")
		if status == "ok" and ldl_path.is_file():
			try:
				import_ldl.import_ldl_file(str(ldl_path), collection)
				lightmapped = sum(1 for obj in bpy.data.objects if obj.type == "MESH" and "lightmap" in obj.data.uv_layers)
			except Exception as e:
				status = f"lightmap error: {type(e).__name__}: {e}"

	value = {"objects": score, "lightmapped": lightmapped}
	delta = ""
	if baseline and "value" in baseline:
		delta = f"{(score - baseline['value']['objects']) * 100:+.1f}% / {lightmapped - baseline['value']['lightmapped']:+d}"
	perfect = status == "ok" and score >= 1.0
	report.add(name, perfect, status=status, value=value, **{"Status": status.split(":")[0], "Objects": score,
		"Lightmapped meshes": lightmapped, "vs. baseline": delta, "Differences": [status] if "error" in status else diffs})

	if "error" in status:
		if baseline and baseline.get("status") == status:
			pytest.xfail("known: " + status)
		pytest.fail(status)
	if baseline and "value" in baseline:
		assert score >= baseline["value"]["objects"] - 1e-9, f"Objects: {baseline['value']['objects'] * 100:.1f}% -> {score * 100:.1f}%\n" + "\n".join(diffs)
		assert lightmapped >= baseline["value"]["lightmapped"], f"Lightmapped meshes: {baseline['value']['lightmapped']} -> {lightmapped}"
