# SPDX-License-Identifier: GPL-3.0-or-later
"""Classifies .ldo files by the format features they use, and picks a small subset that uses all of them.

The subset is stored in data/characteristic_subset.json, with the reasons why each file is in it.
"""
import json

import numpy as np

from test_tools import DATA, ldo

SUBSET_PATH = DATA / "characteristic_subset.json"

def flag_names(cls, mask=0xFFFFFFFF):
	names = {value: name for name, value in vars(cls).items() if name.startswith("FLAG_")}
	def describe(flags):
		result = []
		for bit in range(32):
			value = 1 << bit
			if flags & value & mask:
				result.append(f"{cls.__name__}.{names[value]}" if value in names else f"{cls.__name__}.flags 0x{value:04X}")
		return result
	return describe

material_flags = flag_names(ldo.Material)
mesh_flags = flag_names(ldo.Mesh, ~ldo.Mesh.MASK_FORMATCOUNT)

def features(obj):
	"""The format features one ldo.Object uses, as short reasons that name the code internals"""
	found = set()
	if len(obj.atomics) > 1:
		found.add("several Atomics")
	for atomic in obj.atomics:
		if atomic.hierarchy is None:
			found.add("Atomic.end_of_file stub (no geometry)")
			continue
		if atomic.is_animated:
			found.add(f"Atomic.is_animated = {atomic.is_animated}")

		names = [m.name for m in atomic.materials]
		if len(set(names)) < len(names):
			found.add("duplicate Material.name in an Atomic")
		used = {g.material_index for mesh in atomic.meshes for g in mesh.index_groups}
		if len(used) < len(atomic.materials):
			found.add("Material not used by any IndexGroup")
		for material in atomic.materials:
			found.update(material_flags(material.flags))
			for field in ("color1", "color2"):
				color = getattr(material, field)
				if color is not None and color[3] != 255:
					found.add(f"Material.{field} alpha != 255")
			if "." in material.name:
				found.add("'.' in Material.name")
			for field in ("texture", "envmap"):
				if getattr(material, field) and "." in getattr(material, field):
					found.add(f"'.' in Material.{field}")

		mesh_ids = set()
		for mesh in atomic.meshes:
			mesh_ids.add(mesh.mesh_ID)
			found.update(mesh_flags(mesh.flags))
			if not mesh.flags & ldo.Mesh.FLAG_LIGHTMAPPED:
				found.add("Mesh without FLAG_LIGHTMAPPED")
			if mesh.particle_file is not None:
				continue
			found.add(f"Mesh.vertex_format {list(mesh.vertex_format)}")
			if len(mesh.index_groups) > 1:
				found.add("several IndexGroups in a Mesh")
			if not mesh.index_groups:
				found.add("Mesh without IndexGroups")
			if mesh.index_groups:
				referenced = np.unique(np.concatenate([np.array(g.indices, dtype=np.int64).ravel() for g in mesh.index_groups if g.indices] or [np.zeros(0, dtype=np.int64)]))
				if len(referenced) < len(mesh.vertex_groups):
					found.add("VertexGroup not used by any triangle")

		node_names = []
		def visit(node, depth, parent_is_mesh):
			for child in node.children:
				node_names.append(child.node_name)
				is_mesh = child.child_ID in mesh_ids
				if not is_mesh:
					found.add("dummy Node (no Mesh with its child_ID)")
				if depth >= 1:
					found.add("nested Node (depth >= 2)")
				if is_mesh and parent_is_mesh:
					found.add("Mesh Node parented to a Mesh Node")
				if child.node_name == "No Name":
					found.add("Node.node_name 'No Name'")
				elif "." in child.node_name:
					found.add("'.' in Node.node_name")
				if child.translation is not None:
					found.add(f"Node.flags MASK_TRANSLATETYPE 0x{child.flags & ldo.Node.MASK_TRANSLATETYPE:02X}")
					matrix = np.array(child.translation)[:3, :3]
					if np.linalg.det(matrix) < 0:
						found.add("mirrored Node.translation (det < 0)")
					if not np.allclose(matrix @ matrix.T, np.identity(3), atol=1e-3):
						found.add("scaled or sheared Node.translation")
				visit(child, depth + 1, is_mesh)
		visit(atomic.hierarchy, 0, False)
		if len(set(node_names)) < len(node_names):
			found.add("duplicate Node.node_name")
	return found

def select(file_features, sizes):
	"""Greedy set cover. Repeatedly takes the file with the most uncovered features, the smaller one on ties.
	Returns {path: [features it was picked for]}"""
	uncovered = set().union(*file_features.values()) if file_features else set()
	subset = {}
	while uncovered:
		best = max(file_features, key=lambda path: (len(file_features[path] & uncovered), -sizes[path], path))
		subset[best] = sorted(file_features[best] & uncovered)
		uncovered -= file_features[best]
	return dict(sorted(subset.items(), key=lambda item: item[0].lower()))

def load_subset():
	"""{game: {path: [reasons]}}"""
	if not SUBSET_PATH.is_file():
		return {}
	return json.loads(SUBSET_PATH.read_text())

def save_subset(game_name, subset):
	data = load_subset()
	data[game_name] = subset
	SUBSET_PATH.write_text(json.dumps(dict(sorted(data.items())), indent=1) + "\n")
