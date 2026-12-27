# SPDX-License-Identifier: GPL-3.0-or-later
"""Checks the connected values (marked with a warning sign in docs/ldo.md and docs/ldl.md) against the game files.

Counts and sizes that the reader needs to get through the file at all are covered by the byte-identical rewrite:
if ldo.write(ldo.read(file)) gives the same bytes, every stored count and size equals the recalculated one.
Fast run: the characteristic subset. With --full: all unmodified game files.
"""
import functools, io, os

import pytest

import characteristic
from test_tools import file_params, game, read_ldo, ldo, ldl

def pytest_generate_tests(metafunc):
	only = None if metafunc.config.getoption("--full") else characteristic.load_subset()
	if "ldo_file" in metafunc.fixturenames:
		metafunc.parametrize("game_name, ldo_file", file_params(".ldo", only=only))
	if "ldl_file" in metafunc.fixturenames:
		metafunc.parametrize("game_name, ldl_file", file_params(".ldl"))

# --- .ldo ---

def ldo_rule_violations(obj):
	"""All broken rules of docs/ldo.md, as messages"""
	broken = []
	for ida, atomic in enumerate(obj.atomics):
		where = f"atomic {ida}"
		if atomic.end_of_file:
			if atomic.hierarchy is not None or atomic.meshes or atomic.materials:
				broken.append(f"{where}: end_of_file is 1, but the atomic has content")
			continue

		# Nodes have IDs in file order, a root 0/0 without name or transform, and the parent_ID of the containing node
		root = atomic.hierarchy
		if (root.child_ID, root.parent_ID) != (0, 0) or root.node_name not in ("", "No Name") or root.flags & ldo.Node.MASK_TRANSLATETYPE:
			broken.append(f"{where}: root node is not 0/0 without name and transform")
		next_id = 1
		child_ids = set()
		def visit(node):
			nonlocal next_id
			for child in node.children:
				if child.child_ID != next_id:
					broken.append(f"{where}: node '{child.node_name}' has child_ID {child.child_ID}, expected {next_id} (file order)")
				next_id = child.child_ID + 1
				child_ids.add(child.child_ID)
				if child.parent_ID != node.child_ID:
					broken.append(f"{where}: node '{child.node_name}' has parent_ID {child.parent_ID}, but is inside node {child.child_ID}")
				name = "" if child.node_name == "No Name" else child.node_name
				if len(name) > ldo.Node.MASK_NAMELENGTH or (child.flags & ldo.Node.MASK_NAMELENGTH) != len(name):
					broken.append(f"{where}: node '{child.node_name}': flags & MASK_NAMELENGTH != name length")
				visit(child)
		visit(root)

		mesh_ids = []
		for idm, mesh in enumerate(atomic.meshes):
			place = f"{where} / mesh {idm}"
			if mesh.particle_file is None:
				mesh_ids.append(mesh.mesh_ID)
			if mesh.particle_file is not None:
				continue # Particle meshes (original version) have no node, so their mesh_ID is 0
			if mesh.mesh_ID == 0 or mesh.mesh_ID not in child_ids:
				broken.append(f"{place}: mesh_ID {mesh.mesh_ID} is not the child_ID of a node")
			if (mesh.flags & ldo.Mesh.MASK_FORMATCOUNT) != len(mesh.vertex_format):
				broken.append(f"{place}: flags low byte {mesh.flags & 0xFF} != {len(mesh.vertex_format)} vertex formats")
			if mesh.flags & ldo.Mesh.FLAG_PARTICLE and not obj.is_old_version():
				broken.append(f"{place}: FLAG_PARTICLE in the Steam version")
			material_indices = [g.material_index for g in mesh.index_groups]
			if len(set(material_indices)) != len(material_indices):
				broken.append(f"{place}: a material_index appears in several IndexGroups")
			for group in mesh.index_groups:
				if group.material_index >= len(atomic.materials):
					broken.append(f"{place}: material_index {group.material_index} >= material_count {len(atomic.materials)}")
				if not group.indices:
					broken.append(f"{place}: IndexGroup with triangle_count 0")
				if any(i >= len(mesh.vertex_groups) for triangle in group.indices for i in triangle):
					broken.append(f"{place}: index >= vertex_count {len(mesh.vertex_groups)}")
		if len(set(mesh_ids)) != len(mesh_ids):
			broken.append(f"{where}: mesh_IDs are not unique")
	return broken

def test_ldo_rules(game_name, ldo_file):
	data, obj = read_ldo(game_name, ldo_file)
	out = io.BytesIO()
	ldo.write(out, obj)
	assert out.getvalue() == data, "ldo.write(ldo.read(file)) does not reproduce the file"
	broken = ldo_rule_violations(obj)
	assert not broken, "\n".join(broken)

# --- .ldl ---

@functools.lru_cache(maxsize=None)
def first_atomic_meshes(game_name, ldo_path):
	"""(flags, vertex count, vertex_format) of the meshes in the first atomic, or None if the file does not exist.
	Particle meshes (original version) are left out: lightmaps don't count them"""
	data = game(game_name)
	if ldo_path.lower() not in {p.lower() for p in data.vanilla_files(".ldo")}:
		return None
	_, obj = read_ldo(game_name, ldo_path)
	return tuple((m.flags, len(m.vertex_groups), tuple(m.vertex_format)) for m in obj.atomics[0].meshes if m.particle_file is None)

def test_ldl_rewrite(game_name, ldl_file):
	data = game(game_name).read(ldl_file)
	lightmap = ldl.read(io.BytesIO(data))
	expected = (None,) if game_name == "original" else (16, 32)
	assert lightmap.precision in expected, f"precision {lightmap.precision}, expected one of {expected}"
	out = io.BytesIO()
	ldl.write(out, lightmap)
	assert out.getvalue() == data, "ldl.write(ldl.read(file)) does not reproduce the file"

@pytest.mark.slow
def test_ldl_rules(game_name, ldl_file):
	lightmap = ldl.read(io.BytesIO(game(game_name).read(ldl_file)))
	uvw1 = ldo.Mesh.FormatList.index(ldo.Mesh.get_format("Textcoord1uvw"))
	broken = []
	for object_lightmap in lightmap.lightmaps:
		# geometry/X.ldo relative to Gfx/models/; .rws in the original version
		ldo_path = "Gfx/models/" + os.path.splitext(object_lightmap.name)[0] + ".ldo"
		meshes = first_atomic_meshes(game_name, ldo_path)
		if meshes is None:
			continue # Some lightmaps refer to models that are not in the game data (e.g. ANT_Out_Sea.ldo)
		if len(meshes) != len(object_lightmap.mesh_lightmaps):
			broken.append(f"{object_lightmap.name}: {len(object_lightmap.mesh_lightmaps)} MeshLightmaps, but {len(meshes)} meshes in atomic 0")
			continue
		for iml, mesh_lightmap in enumerate(object_lightmap.mesh_lightmaps):
			flags, vertex_count, vertex_format = meshes[len(meshes) - 1 - iml] # Reverse order
			uv_count = len(mesh_lightmap.data)
			place = f"{object_lightmap.name} / mesh_lightmaps[{iml}]"
			if uv_count not in (0, vertex_count):
				broken.append(f"{place}: uv_count {uv_count}, but the mesh has {vertex_count} vertices")
			if uv_count and not flags & ldo.Mesh.FLAG_LIGHTMAPPED:
				broken.append(f"{place}: UVs for a mesh without FLAG_LIGHTMAPPED")
			if uv_count and uvw1 in vertex_format:
				broken.append(f"{place}: UVs for a mesh with Textcoord1uvw")
	assert not broken, "\n".join(broken[:30])
