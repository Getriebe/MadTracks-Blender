# SPDX-License-Identifier: GPL-3.0-or-later
"""Exports scenes built in the test, for cases the game files don't contain"""
import io

import bpy, bmesh, mathutils
import pytest

from test_tools import ldo, export_ldo
from io_scene_madtracks import compat, shader

def material(name, color):
	mtl = bpy.data.materials.new(name)
	mtl.use_nodes = True
	mtl.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = color
	return mtl

def mesh_object(name, slots, face_slots):
	"""One separate triangle per entry of face_slots, using that material slot"""
	verts, faces = [], []
	for i in range(len(face_slots)):
		verts += [(i, 0, 0), (i + 1, 0, 0), (i, 1, 0)]
		faces.append((3 * i, 3 * i + 1, 3 * i + 2))
	me = bpy.data.meshes.new(name)
	me.from_pydata(verts, [], faces)
	me.uv_layers.new(name="UVMap")
	for slot in slots:
		me.materials.append(slot)
	for poly, slot in zip(me.polygons, face_slots):
		poly.material_index = slot
	return bpy.data.objects.new(name, me)

def ldo_collection(name, objects):
	root = bpy.data.collections.new(name)
	bpy.context.scene.collection.children.link(root)
	atomic = bpy.data.collections.new("Atomic 0")
	root.children.link(atomic)
	for obj in objects:
		atomic.objects.link(obj)
	return root

def export(root):
	"""Exports and reads the result back"""
	out = io.BytesIO()
	ldo.write(out, export_ldo.LDOExport.from_scene(root))
	return ldo.read(io.BytesIO(out.getvalue()), "test")

def face_materials(obj_ldo, mesh_index=0):
	"""Material of every triangle, as (name, color1)"""
	atomic = obj_ldo.atomics[0]
	result = []
	for group in atomic.meshes[mesh_index].index_groups:
		mtl = atomic.materials[group.material_index]
		result += [(mtl.name, tuple(mtl.color1))] * len(group.indices)
	return sorted(result)

RED, GREEN, BLUE = (1, 0, 0, 1), (0, 1, 0, 1), (0, 0, 1, 1)
RED_BYTES, GREEN_BYTES, BLUE_BYTES = (255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255)

def test_duplicate_names_keep_their_suffix():
	"""'Paint' and 'Paint.001' in one atomic must stay two materials"""
	paint, paint_001 = material("Paint", RED), material("Paint", GREEN)
	assert paint_001.name == "Paint.001"
	result = export(ldo_collection("Obj", [mesh_object("Mesh", [paint, paint_001], [0, 1, 1])]))
	assert face_materials(result) == [("Paint", RED_BYTES), ("Paint.001", GREEN_BYTES), ("Paint.001", GREEN_BYTES)]

def test_unique_suffix_is_removed():
	bpy.data.materials.remove(material("Paint", BLUE))
	paint_001 = material("Paint", RED)
	paint_001.name = "Paint.001"
	result = export(ldo_collection("Obj", [mesh_object("Mesh", [paint_001], [0])]))
	assert [m.name for m in result.atomics[0].materials] == ["Paint"]

def test_empty_and_unused_slots():
	used, unused = material("Used", RED), material("Unused", GREEN)
	result = export(ldo_collection("Obj", [mesh_object("Mesh", [None, used, unused], [1, 1])]))
	assert face_materials(result) == [("Used", RED_BYTES)] * 2
	assert len(result.atomics[0].meshes[0].index_groups) == 1

def test_faces_without_material_are_an_error():
	with pytest.raises(Exception, match="without a material"):
		export(ldo_collection("Obj", [mesh_object("Mesh", [None, material("A", RED)], [0, 1])]))

def test_slot_order_differs_between_objects():
	a, b = material("A", RED), material("B", GREEN)
	first = mesh_object("First", [a, b], [0])
	second = mesh_object("Second", [b, a], [0, 1, 1])
	result = export(ldo_collection("Obj", [first, second]))
	by_vertex_count = {len(m.vertex_groups): i for i, m in enumerate(result.atomics[0].meshes)}
	assert face_materials(result, by_vertex_count[3]) == [("A", RED_BYTES)]
	assert face_materials(result, by_vertex_count[9]) == [("A", RED_BYTES), ("A", RED_BYTES), ("B", GREEN_BYTES)]

def test_second_copy_of_a_model():
	"""Importing a model twice gives 'Model.001' with 'Paint.001': exported, both lose the suffix"""
	ldo_collection("Model", [mesh_object("Mesh", [material("Paint", RED)], [0])])
	copy = ldo_collection("Model", [mesh_object("Mesh", [material("Paint", GREEN)], [0])])
	assert copy.name == "Model.001"
	exported = export_ldo.LDOExport.from_scene(copy)
	assert exported.object_name == "Model"
	assert [m.name for m in exported.atomics[0].materials] == ["Paint"]

def test_split_at_uv_seams():
	"""The default cube has 8 vertices, but its UV map needs 14: each vertex of the ldo has one UV"""
	bpy.ops.mesh.primitive_cube_add()
	cube = bpy.context.active_object
	bpy.context.scene.collection.objects.unlink(cube)
	cube.data.materials.append(material("A", RED))
	bm = bmesh.new()
	bm.from_mesh(cube.data)
	bmesh.ops.triangulate(bm, faces=bm.faces)
	bm.to_mesh(cube.data)
	bm.free()
	result = export(ldo_collection("Obj", [cube]))
	mesh = result.atomics[0].meshes[0]
	assert len(mesh.vertex_groups) == 14
	uvs = {}
	for group in mesh.index_groups:
		for triangle in group.indices:
			for index in triangle:
				uvs.setdefault(index, set()).add(tuple(round(v, 5) for v in mesh.vertex_groups[index].get_value("Textcoord0uv", mesh.vertex_format)))
	assert all(len(values) == 1 for values in uvs.values())

def test_mesh_without_uv_map():
	obj = mesh_object("Mesh", [material("A", RED)], [0, 0])
	obj.data.uv_layers.remove(obj.data.uv_layers[0])
	result = export(ldo_collection("Obj", [obj]))
	assert len(result.atomics[0].meshes[0].vertex_groups) == 6

def test_empty_atomic_becomes_stub():
	root = ldo_collection("Obj", [mesh_object("Mesh", [material("A", RED)], [0])])
	root.children.link(bpy.data.collections.new("Atomic 1"))
	result = export(root)
	assert [a.end_of_file for a in result.atomics] == [0, 1]
	with pytest.raises(Exception, match="old version"):
		export_ldo.LDOExport.from_scene(root, old_version=True)

def test_longest_node_name():
	"""Blender names have at most 63 characters, which is exactly what a node name can hold"""
	obj = mesh_object("N" * 70, [material("A", RED)], [0])
	assert len(obj.name) == ldo.Node.MASK_NAMELENGTH
	result = export(ldo_collection("Obj", [obj]))
	assert result.atomics[0].hierarchy.children[0].node_name == "N" * 63

def test_node_name_too_long_for_the_format():
	node = ldo.Node(0, None, 1, 0, "N" * 64, [])
	atomic = ldo.Atomic(0, 0, mathutils.Vector((0, 0, 0, 1)), [], [], ldo.Node(0, None, 0, 0, "No Name", [node]))
	with pytest.raises(Exception, match="too long"):
		ldo.write(io.BytesIO(), ldo.Object("x", 1, 3, 2, 3, [atomic]))

def test_bounds():
	"""Mesh bounds in the mesh's own space, atomic bounds with the node transforms applied, both in game axes.
	Like the original files, the center of the bounding box and the distance to the farthest vertex plus 0.1%"""
	paint = material("Paint", RED)
	parent, child = mesh_object("Parent", [paint], [0]), mesh_object("Child", [paint], [0])
	child.parent = parent
	child.location = (0, 0, 10) # Blender Z (up) is game Y
	root = ldo_collection("Bounds", [parent, child])
	bpy.context.view_layer.update()
	atomic = export(root).atomics[0]
	# Triangle (0,0,0) (1,0,0) (0,1,0) in Blender is (0,0,0) (1,0,0) (0,0,-1) in game axes
	for mesh in atomic.meshes:
		assert tuple(mesh.bounds) == pytest.approx((0.5, 0, -0.5, 0.5 ** 0.5 * 1.001), abs=1e-5)
	assert tuple(atomic.bounds) == pytest.approx((0.5, 5, -0.5, (0.25 + 25 + 0.25) ** 0.5 * 1.001), abs=1e-5)

def emission_export(color=None, strength=None):
	"""FLAG_EMISSIVE set and emissive_strength of a material, exported after setting its emission inputs"""
	mtl = material("Glow", RED)
	bsdf = mtl.node_tree.nodes["Principled BSDF"]
	if color is not None:
		compat.bsdf_input(bsdf, "Emission").default_value = color
	if strength is not None:
		bsdf.inputs["Emission Strength"].default_value = strength
	result = export(ldo_collection("Emission", [mesh_object("Glow", [mtl], [0])])).atomics[0].materials[0]
	return bool(result.flags & ldo.Material.FLAG_EMISSIVE), result.emissive_strength

def test_default_material_is_not_emissive():
	"""Blender 4 defaults to a white Emission Color with strength 0, Blender 3 to black with strength 1"""
	assert emission_export() == (False, None)

@pytest.mark.parametrize("color, strength, expected", [
	((1, 1, 1, 1), 0.5, 0.5),       # Like imported materials
	((0.25, 0.25, 0.25, 1), 2.0, 0.5),
	((0, 0.5, 0.25, 1), 1.0, 0.5),  # A colored emission uses the brightest channel
	((1, 1, 1, 1), 0.0, None),
	((0, 0, 0, 1), 5.0, None),
])
def test_emission_is_color_times_strength(color, strength, expected):
	emissive, value = emission_export(color, strength)
	assert emissive == (expected is not None)
	assert value == (None if expected is None else pytest.approx(expected))

def test_texture_without_color():
	"""A texture linked directly to Base Color is written without FLAG_COLORED1 (with a color, a MixRGB node sits in between)"""
	from test_tools import stub_texture
	mtl = material("Textured", RED)
	nodes, links = mtl.node_tree.nodes, mtl.node_tree.links
	texture = nodes.new("ShaderNodeTexImage")
	texture.image = stub_texture("", "wood")
	links.new(nodes["Principled BSDF"].inputs["Base Color"], texture.outputs["Color"])
	exported = export(ldo_collection("Texture", [mesh_object("Textured", [mtl], [0])])).atomics[0].materials[0]
	assert exported.flags & (ldo.Material.FLAG_TEXTURED | ldo.Material.FLAG_COLORED1) == ldo.Material.FLAG_TEXTURED
	assert exported.texture == "wood" and exported.color1 is None

@pytest.mark.parametrize("animated, lightmapped", [(False, True), (True, False)])
def test_animated_transparent_mesh_is_not_lightmapped(animated, lightmapped):
	"""Like water and halos in the game files. FLAG_ANIMATED comes from the "ldo_flags" property of imported materials"""
	from test_tools import stub_texture
	mtl = material("Water", RED)
	nodes, links = mtl.node_tree.nodes, mtl.node_tree.links
	texture = nodes.new("ShaderNodeTexImage")
	texture.image = stub_texture("", "water")
	links.new(nodes["Principled BSDF"].inputs["Base Color"], texture.outputs["Color"])
	links.new(nodes["Principled BSDF"].inputs["Alpha"], texture.outputs["Alpha"]) # Transparent
	mtl["ldo_flags"] = ldo.Material.FLAG_ANIMATED if animated else 0
	mesh = export(ldo_collection("Water", [mesh_object("Water", [mtl], [0])])).atomics[0].meshes[0]
	assert bool(mesh.flags & ldo.Mesh.FLAG_LIGHTMAPPED) == lightmapped

def test_custom_normals_of_a_rotated_child():
	"""Custom normals are exported in the mesh's own space, also for a mesh parented to a rotated object"""
	paint = material("Paint", RED)
	parent, child = mesh_object("Parent", [paint], [0]), mesh_object("Child", [paint], [0])
	child.parent = parent
	parent.rotation_euler = (0.5, 0, 0)
	child.rotation_euler = (0, 0, 1.0)
	normal = mathutils.Vector((1, 2, 3)).normalized()
	for obj in (parent, child):
		compat.set_auto_smooth(obj.data, True)
		obj.data.normals_split_custom_set_from_vertices([normal] * len(obj.data.vertices))
	root = ldo_collection("Normals", [parent, child])
	bpy.context.view_layer.update()
	expected = ldo.inverse_axis_conversion_matrix.to_3x3() @ normal # Game axes, local space
	for mesh in export(root).atomics[0].meshes:
		for group in mesh.vertex_groups:
			assert tuple(group.get_value("Normal", mesh.vertex_format)) == pytest.approx(tuple(expected), abs=1e-3)

def export_material(mtl):
	return export(ldo_collection("Material", [mesh_object("Material", [mtl], [0])])).atomics[0].materials[0]

def test_default_base_color_is_no_color():
	"""An untouched Base Color is written without FLAG_COLORED1, like imported materials without a color"""
	mtl = bpy.data.materials.new("Plain")
	mtl.use_nodes = True
	exported = export_material(mtl)
	assert not exported.flags & ldo.Material.FLAG_COLORED1 and exported.color1 is None

def test_alpha_of_an_untextured_material():
	"""Alpha below 1 is written as the alpha of color1, with FLAG_TRANSPARENT"""
	mtl = material("Glass", RED)
	mtl.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.25
	exported = export_material(mtl)
	assert exported.flags & ldo.Material.FLAG_TRANSPARENT
	assert tuple(exported.color1) == (255, 0, 0, 64)

def test_legacy_reflection_map():
	"""Scenes imported by older versions have the reflection texture on Roughness and its strength on Specular"""
	from test_tools import stub_texture
	mtl = material("Chrome", RED)
	nodes, links = mtl.node_tree.nodes, mtl.node_tree.links
	bsdf = nodes["Principled BSDF"]
	texture = nodes.new("ShaderNodeTexImage")
	texture.image = stub_texture("", "reflet05")
	links.new(bsdf.inputs["Roughness"], texture.outputs["Color"])
	compat.bsdf_input(bsdf, "Specular").default_value = 0.15
	exported = export_material(mtl)
	assert exported.flags & (ldo.Material.FLAG_ENVMAP | ldo.Material.FLAG_SPECULAR) == ldo.Material.FLAG_ENVMAP | ldo.Material.FLAG_SPECULAR
	assert exported.envmap == "reflet05" and exported.envmapcoeff == pytest.approx(0.15) and exported.specularity == 10.0

# --- MadTracks Shader ---

def shader_material(name="Shader", **values):
	"""A material with the MadTracks Shader. Keyword arguments set its inputs, e.g. Use_Color=False"""
	mtl = bpy.data.materials.new(name)
	node = shader.setup_mt_material(mtl)
	for key, value in values.items():
		socket = node.inputs[key.replace("_", " ")]
		if isinstance(value, bool):
			shader.set_on(socket, value)
		else:
			socket.default_value = value
	return mtl, node

def test_shader_defaults():
	"""A new material is white, with a color and nothing else"""
	exported = export_material(shader_material()[0])
	assert exported.flags == ldo.Material.FLAG_COLORED1 and tuple(exported.color1) == (255, 255, 255, 255)

def test_shader_without_color():
	exported = export_material(shader_material(Use_Color=False, Color=RED)[0])
	assert exported.flags == 0 and exported.color1 is None

@pytest.mark.parametrize("transparent", [False, True]) # Alpha Blend+Cut off is opaque
def test_shader_texture(transparent):
	from test_tools import stub_texture
	mtl, node = shader_material(Color=RED)
	shader.set_on(node.inputs["Alpha Blend+Cut"], transparent)
	shader.texture_node(node).image = stub_texture("", "wood")
	exported = export_material(mtl)
	assert exported.texture == "wood" and tuple(exported.color1) == RED_BYTES
	assert bool(exported.flags & ldo.Material.FLAG_TRANSPARENT) == transparent

def test_shader_alpha_below_one():
	"""Written as the alpha of color1, white without a color, like a Principled BSDF"""
	exported = export_material(shader_material(Use_Color=False, Alpha=0.25)[0])
	assert exported.flags == ldo.Material.FLAG_COLORED1 | ldo.Material.FLAG_TRANSPARENT
	assert tuple(exported.color1) == (255, 255, 255, 64)

def test_shader_emission_and_highlight():
	exported = export_material(shader_material(Emission_Strength=0.5, Highlight_Exponent=10.0)[0])
	assert exported.flags & ldo.Material.FLAG_EMISSIVE and exported.emissive_strength == pytest.approx(0.5)
	assert exported.flags & ldo.Material.FLAG_SPECULAR and exported.specularity == 10.0

@pytest.mark.parametrize("with_image", [False, True])
def test_shader_reflection_map(with_image):
	"""Only an Environment Texture with an image writes a reflection map. The highlight stays independent"""
	from test_tools import stub_texture
	mtl, node = shader_material(Reflection_Strength=0.3)
	if with_image:
		shader.reflection_map_node(node).image = stub_texture("", "reflet05")
	exported = export_material(mtl)
	assert bool(exported.flags & ldo.Material.FLAG_ENVMAP) == with_image
	assert not exported.flags & ldo.Material.FLAG_SPECULAR
	if with_image:
		assert exported.envmap == "reflet05" and exported.envmapcoeff == pytest.approx(0.3)

def test_shader_group_is_shared_and_found_renamed():
	"""All materials use one group, which is recognised by its property rather than its name"""
	first, second = shader_material("A")[1], shader_material("B")[1]
	assert first.node_tree == second.node_tree
	first.node_tree.name = "Renamed"
	exported = export_material(shader_material("C", Highlight_Exponent=10.0)[0])
	assert exported.flags & ldo.Material.FLAG_SPECULAR

def test_lightmap_is_not_exported():
	"""Importing a level connects its lightmap to the Lightmap input of a copy of the material"""
	from test_tools import stub_texture
	from io_scene_madtracks import import_ldl
	mtl, node = shader_material(Color=RED)
	shader.texture_node(node).image = stub_texture("", "wood")
	lightmapped = import_ldl.LDLImport.make_lightmap_material_from_existing(mtl, stub_texture("", "level_lgt0000"))
	assert shader.find_mt_shader_node(lightmapped).inputs["Lightmap"].is_linked
	exported = export_material(lightmapped)
	assert exported.flags == ldo.Material.FLAG_COLORED1 | ldo.Material.FLAG_TEXTURED
	assert exported.texture == "wood" and tuple(exported.color1) == RED_BYTES

