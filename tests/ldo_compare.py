# SPDX-License-Identifier: GPL-3.0-or-later
"""Compares two ldo.Object structures and scores how similar they are, per area.

Vertex data is compared with numpy on whole arrays. If the vertex order survived (the usual case), the
arrays are compared row by row; otherwise vertices are matched by position with a KD-tree.
"""
import numpy as np
import mathutils

from io_scene_madtracks import ldo

AREAS = ("header", "materials", "hierarchy", "geometry", "other")
MAX_DIFFS = 50

POSITION_TOLERANCE = 1e-4 # Relative to the size of the mesh
NORMAL_MIN_COS = 0.999 # About 2.5 degrees
UV_TOLERANCE = 1e-4
COLOR_TOLERANCE = 1 # Byte values
FLOAT_RTOL = 1e-4

MATERIAL_FIELDS = ("flags", "color1", "color2", "specularity", "texture", "emissive_strength", "envmapcoeff", "envmap", "animation")

class Comparison:
	def __init__(self):
		self.matched = dict.fromkeys(AREAS, 0)
		self.total = dict.fromkeys(AREAS, 0)
		self.diffs = []

	def count(self, area, matched, total, where, what):
		self.matched[area] += matched
		self.total[area] += total
		if matched < total and len(self.diffs) < MAX_DIFFS:
			self.diffs.append(f"{where}: {what}" if total == 1 else f"{where}: {what} ({total - matched} of {total} differ)")

	def check(self, area, ok, where, what):
		self.count(area, 1 if ok else 0, 1, where, what)

	def score(self, area):
		return 1.0 if self.total[area] == 0 else self.matched[area] / self.total[area]

	@property
	def scores(self):
		scores = {area: self.score(area) for area in AREAS}
		scores["total"] = sum(scores.values()) / len(AREAS)
		return scores

def values_equal(a, b):
	if isinstance(a, float) or isinstance(b, float):
		return a is not None and b is not None and abs(a - b) <= FLOAT_RTOL * max(1.0, abs(a), abs(b))
	return a == b

def compare(original, exported):
	c = Comparison()
	c.check("header", original.object_name == exported.object_name, "object_name", f"'{original.object_name}' != '{exported.object_name}'")
	for field in ("object_version", "atomic_version", "mesh_version", "material_version"):
		a, b = getattr(original, field), getattr(exported, field)
		c.check("header", a == b, field, f"{a} != {b}")
	c.check("header", len(original.atomics) == len(exported.atomics), "atomic_count", f"{len(original.atomics)} != {len(exported.atomics)}")

	empty = ldo.Atomic(0, 0, None, [], [], None)
	for ida in range(max(len(original.atomics), len(exported.atomics))):
		a = original.atomics[ida] if ida < len(original.atomics) else empty
		b = exported.atomics[ida] if ida < len(exported.atomics) else empty
		compare_atomic(c, f"atomic {ida}", a, b)
	return c

def compare_atomic(c, where, a, b):
	for field in ("end_of_file", "is_animated"):
		c.check("other", getattr(a, field) == getattr(b, field), f"{where} / {field}", f"{getattr(a, field)} != {getattr(b, field)}")
	c.check("other", bounds_equal(a.bounds, b.bounds), f"{where} / bounds", f"{fmt(a.bounds)} != {fmt(b.bounds)}")

	material_pairs = compare_materials(c, where, a.materials, b.materials)
	node_paths_a = compare_hierarchy(c, where, a.hierarchy, b.hierarchy)
	node_paths_b = node_paths(b.hierarchy)
	compare_meshes(c, where, a, b, material_pairs, node_paths_a, node_paths_b)

# --- Materials ---

def compare_materials(c, where, materials_a, materials_b):
	"""Pairs materials by name, the rest by order. Returns {index in a: index in b}"""
	unused = list(range(len(materials_b)))
	pairs = {}
	for ia, material in enumerate(materials_a):
		match = next((ib for ib in unused if materials_b[ib].name == material.name), None)
		if match is not None:
			pairs[ia] = match
			unused.remove(match)
	for ia in range(len(materials_a)):
		if ia not in pairs and unused:
			pairs[ia] = unused.pop(0)

	for ia, material in enumerate(materials_a):
		place = f"{where} / material {ia} ({material.name})"
		ib = pairs.get(ia)
		if ib is None:
			c.count("materials", 0, 1 + len(MATERIAL_FIELDS), place, "missing in export")
			continue
		other = materials_b[ib]
		c.check("materials", material.name == other.name, place + " / name", f"'{material.name}' != '{other.name}'")
		for field in MATERIAL_FIELDS:
			va, vb = getattr(material, field), getattr(other, field)
			if field == "flags":
				c.check("materials", va == vb, place + " / flags", f"0x{va:04X} != 0x{vb:04X}")
			else:
				c.check("materials", values_equal(va, vb), place + " / " + field, f"{va!r} != {vb!r}")
	for ib in unused:
		c.check("materials", False, f"{where} / material {ib} ({materials_b[ib].name})", "only in export")
	return pairs

# --- Hierarchy ---

def node_paths(root):
	"""{child_ID: path of node names}, in file order"""
	paths = {}
	def visit(node, prefix):
		for child in node.children:
			path = prefix + child.node_name
			paths[child.child_ID] = (path, child)
			visit(child, path + "/")
	if root is not None:
		visit(root, "")
	return paths

def matrix_equal(a, b):
	a = np.identity(4) if a is None else np.array(a)
	b = np.identity(4) if b is None else np.array(b)
	return np.allclose(a, b, rtol=FLOAT_RTOL, atol=1e-4)

def compare_hierarchy(c, where, root_a, root_b):
	paths_a, paths_b = node_paths(root_a), node_paths(root_b)
	by_path = {}
	for path, node in paths_b.values():
		by_path.setdefault(path, []).append(node)
	for path, node in paths_a.values():
		place = f"{where} / node '{path}'"
		candidates = by_path.get(path)
		if not candidates:
			c.count("hierarchy", 0, 2, place, "no node with this name path in export")
			continue
		match = next((n for n in candidates if matrix_equal(node.translation, n.translation)), None)
		c.check("hierarchy", True, place, "")
		c.check("hierarchy", match is not None, place + " / matrix", "differs")
		candidates.remove(match if match is not None else candidates[0])
	for nodes in by_path.values():
		for node in nodes:
			c.check("hierarchy", False, f"{where} / node '{node.node_name}'", "only in export")
	return paths_a

# --- Meshes ---

def column_ranges(vertex_format):
	"""{format name: (first column, column count)} for the vertex_data of a mesh"""
	ranges, offset = {}, 0
	for format_id in vertex_format:
		_, count, name = ldo.Mesh.FormatList[format_id]
		ranges[name] = (offset, count)
		offset += count
	return ranges

class MeshArrays:
	"""The vertex data of one mesh as numpy arrays"""
	def __init__(self, mesh):
		self.mesh = mesh
		data = np.array([g.vertex_data for g in mesh.vertex_groups], dtype=np.float64)
		self.count = len(mesh.vertex_groups)
		if self.count == 0:
			data = np.zeros((0, sum(ldo.Mesh.FormatList[f][1] for f in mesh.vertex_format)))
		ranges = column_ranges(mesh.vertex_format)
		def get(name, columns=None):
			if name not in ranges:
				return None
			first, count = ranges[name]
			return data[:, first:first + (columns or count)]
		self.position = get("Vertex")
		self.normal = get("Normal")
		self.color = get("Color")
		# UV sets in order, as the importer reads them. UVW keeps only U and V. The Textcoord1uvw placeholder is not exported
		self.uvs = []
		for i in range(4):
			for name, columns in ((f"Textcoord{i}uv", 2), (f"Textcoord{i}uvw", 2), (f"Textcoord{i}u", 1)):
				if name in ranges and name != "Textcoord1uvw":
					self.uvs.append((name, get(name, columns)))
					break
		self.other = [name for name in ("Tangent", "Binormal") if name in ranges]
		self.size = float(np.abs(self.position).max()) if self.position is not None and self.count else 1.0

def pair_meshes(a, b, node_paths_a, node_paths_b):
	"""Pairs meshes by node name and vertex count, then by vertex count, then by order"""
	meshes_a = [m for m in a.meshes]
	unused = list(range(len(b.meshes)))
	pairs = {}
	def path(mesh, paths):
		entry = paths.get(mesh.mesh_ID)
		return entry[0] if entry else None
	for ia, mesh in enumerate(meshes_a):
		match = next((ib for ib in unused if len(b.meshes[ib].vertex_groups) == len(mesh.vertex_groups)
					  and path(b.meshes[ib], node_paths_b) == path(mesh, node_paths_a)), None)
		if match is not None:
			pairs[ia] = match
			unused.remove(match)
	for ia, mesh in enumerate(meshes_a):
		if ia in pairs:
			continue
		match = next((ib for ib in unused if len(b.meshes[ib].vertex_groups) == len(mesh.vertex_groups)), None)
		if match is None and unused:
			match = unused[0]
		if match is not None:
			pairs[ia] = match
			unused.remove(match)
	return pairs, unused

def compare_meshes(c, where, a, b, material_pairs, node_paths_a, node_paths_b):
	pairs, unused = pair_meshes(a, b, node_paths_a, node_paths_b)
	for ia, mesh in enumerate(a.meshes):
		place = f"{where} / mesh {ia}"
		if mesh.particle_file is not None:
			place += f" (particle {mesh.particle_file})"
		entry = node_paths_a.get(mesh.mesh_ID)
		if entry:
			place += f" ('{entry[0]}')"
		ib = pairs.get(ia)
		other = b.meshes[ib] if ib is not None else None
		compare_mesh(c, place, mesh, other, a.materials, b.materials, material_pairs)
	for ib in unused:
		mesh = b.meshes[ib]
		c.count("geometry", 0, max(1, len(mesh.vertex_groups)), f"{where} / export mesh {ib}", "only in export")

def compare_mesh(c, place, mesh_a, mesh_b, materials_a, materials_b, material_pairs):
	A = MeshArrays(mesh_a)
	triangles_a = sum(len(g.indices) for g in mesh_a.index_groups)
	if mesh_b is None:
		c.count("geometry", 0, max(1, A.count + triangles_a), place, "missing in export")
		c.count("other", 0, 3, place, "missing in export")
		return
	B = MeshArrays(mesh_b)

	# The exporter writes UVW as UV and drops the Textcoord1uvw placeholder (see Tests.md). The low byte of the flags is the format count
	format_a, format_b = exported_vertex_format(mesh_a.vertex_format), list(mesh_b.vertex_format)
	c.check("other", mesh_a.flags & ~0xFF == mesh_b.flags & ~0xFF, place + " / flags", f"0x{mesh_a.flags:04X} != 0x{mesh_b.flags:04X}")
	c.check("other", format_a == format_b, place + " / vertex_format", f"{list(mesh_a.vertex_format)} != {format_b}")
	c.check("other", bounds_equal(mesh_a.bounds, mesh_b.bounds), place + " / bounds", f"{fmt(mesh_a.bounds)} != {fmt(mesh_b.bounds)}")

	tolerance = POSITION_TOLERANCE * max(1.0, A.size)
	mapping = map_vertices(A, B, tolerance)
	mapped = mapping >= 0
	extra = max(0, B.count - A.count)
	c.count("geometry", int(mapped.sum()), A.count + extra, place + " / Vertex", f"positions, {A.count} vs {B.count} vertices")

	def compare_attribute(name, values_a, values_b, equal, ignore=None):
		if values_a is None and values_b is None:
			return
		if values_a is None or values_b is None:
			c.count("geometry", 0, max(A.count, B.count), place + " / " + name, "only in " + ("export" if values_a is None else "original"))
			return
		ok = np.zeros(A.count, dtype=bool)
		if mapped.any():
			ok[mapped] = equal(values_a[mapped], values_b[mapping[mapped]])
		if ignore is not None and ignore.any():
			c.count("geometry", int(ok[~ignore].sum()), int((~ignore).sum()), place + " / " + name, "values")
			return
		c.count("geometry", int(ok.sum()), A.count, place + " / " + name, "values")

	def normals_equal(na, nb):
		na = na / np.maximum(np.linalg.norm(na, axis=1, keepdims=True), 1e-12)
		nb = nb / np.maximum(np.linalg.norm(nb, axis=1, keepdims=True), 1e-12)
		return (na * nb).sum(axis=1) >= NORMAL_MIN_COS
	def close(tolerance):
		return lambda va, vb: (np.abs(va - vb) <= tolerance).all(axis=1)

	# Blender cannot store a custom normal on a vertex whose faces all have zero area (see Tests.md)
	compare_attribute("Normal", A.normal, B.normal, normals_equal, zero_area_vertices(mesh_a, A))
	compare_attribute("Color", A.color, B.color, close(COLOR_TOLERANCE))
	for i in range(max(len(A.uvs), len(B.uvs))):
		name = A.uvs[i][0] if i < len(A.uvs) else B.uvs[i][0]
		va = A.uvs[i][1] if i < len(A.uvs) else None
		vb = B.uvs[i][1] if i < len(B.uvs) else None
		if va is not None and vb is not None and va.shape[1] != vb.shape[1]:
			vb = vb[:, :va.shape[1]]
		compare_attribute(f"UV set {i} ({name})", va, vb, close(UV_TOLERANCE))
	for name in A.other:
		if name not in B.other:
			c.count("geometry", 0, A.count, place + " / " + name, "not exported")

	compare_triangles(c, place, mesh_a, mesh_b, mapping, materials_a, materials_b, material_pairs)

def zero_area_vertices(mesh, arrays):
	"""Vertices used only by triangles with zero area"""
	triangles = [t for group in mesh.index_groups for t in group.indices]
	result = np.zeros(arrays.count, dtype=bool)
	if not triangles or arrays.position is None:
		return result
	triangles = np.array(triangles, dtype=np.int64)
	p = arrays.position[triangles]
	area = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1) / 2
	result[np.unique(triangles)] = True
	result[np.unique(triangles[area > 1e-9 * arrays.size ** 2])] = False
	return result

def exported_vertex_format(vertex_format):
	"""The vertex format the exporter writes for the same data. Textcoord0uvw becomes Textcoord0uv, Textcoord1uvw is dropped"""
	return [{11: 7}.get(f, f) for f in vertex_format if f != 12]

def map_vertices(A, B, tolerance):
	"""Index of the matching vertex in B for each vertex of A, or -1"""
	if A.count == 0 or B.position is None or A.position is None:
		return np.full(A.count, -1, dtype=np.int64)
	if A.count == B.count:
		same = (np.abs(A.position - B.position) <= tolerance).all(axis=1)
		if same.mean() >= 0.99: # Vertex order survived
			return np.where(same, np.arange(A.count, dtype=np.int64), -1) # int64: np.arange gives int32 on Windows
	# The vertex order changed. Pair with the nearest vertex within the tolerance, preferring the same UVs
	tree = mathutils.kdtree.KDTree(B.count)
	for i, co in enumerate(B.position):
		tree.insert(co, i)
	tree.balance()
	uv_a = A.uvs[0][1] if A.uvs else None
	uv_b = B.uvs[0][1] if B.uvs else None
	mapping = np.full(A.count, -1, dtype=np.int64)
	used = np.zeros(B.count, dtype=bool)
	for i, co in enumerate(A.position):
		candidates = [index for _, index, _ in tree.find_range(co, tolerance) if not used[index]]
		if not candidates:
			continue
		if uv_a is not None and uv_b is not None and len(candidates) > 1:
			candidates.sort(key=lambda index: np.abs(uv_a[i] - uv_b[index][:uv_a.shape[1]]).sum())
		mapping[i] = candidates[0]
		used[candidates[0]] = True
	return mapping

def triangle_keys(mesh, material_names, vertex_limit, mapping=None):
	"""One int64 per triangle, made of the material and its three vertex indices, rotated so the smallest comes first"""
	keys = []
	for group in mesh.index_groups:
		if not group.indices:
			continue
		triangles = np.array(group.indices, dtype=np.int64)
		if mapping is not None:
			triangles = mapping[triangles]
			triangles = triangles[(triangles >= 0).all(axis=1)]
		start = triangles.argmin(axis=1)
		triangles = np.take_along_axis(triangles, (start[:, None] + np.arange(3)) % 3, axis=1)
		material = material_names.get(group.material_index, -1) + 1
		keys.append(((material * vertex_limit + triangles[:, 0]) * vertex_limit + triangles[:, 1]) * vertex_limit + triangles[:, 2])
	return np.concatenate(keys) if keys else np.zeros(0, dtype=np.int64)

def compare_triangles(c, place, mesh_a, mesh_b, mapping, materials_a, materials_b, material_pairs):
	# Material indices of both files are translated to the index in a, so groups compare by material
	names_a = {i: i for i in range(len(materials_a))}
	names_b = {ib: ia for ia, ib in material_pairs.items()}
	limit = max(len(mesh_a.vertex_groups), len(mesh_b.vertex_groups), 1) # Same encoding for both meshes
	total_a = sum(len(g.indices) for g in mesh_a.index_groups)
	total_b = sum(len(g.indices) for g in mesh_b.index_groups)
	keys_a = triangle_keys(mesh_a, names_a, limit, mapping)
	keys_b = triangle_keys(mesh_b, names_b, limit)
	matched = int(np.isin(keys_a, keys_b).sum())
	c.count("geometry", matched, max(total_a, total_b), place + " / triangles", f"{total_a} vs {total_b} triangles, compared with their material")

# --- Helpers ---

def bounds_equal(a, b):
	if a is None or b is None:
		return a is None and b is None
	a, b = np.array(a), np.array(b)
	return np.allclose(a[:3], b[:3], atol=1e-3 * max(1.0, abs(a[3]))) and abs(a[3] - b[3]) <= 1e-2 * max(1e-3, abs(a[3]))

def fmt(vector):
	return "None" if vector is None else "(" + ", ".join(f"{v:.3f}" for v in vector) + ")"
