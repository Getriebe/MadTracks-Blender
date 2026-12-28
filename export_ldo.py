# SPDX-License-Identifier: GPL-3.0-or-later
import bpy, bmesh, mathutils
import time, os
import numpy as np

from . import ldo, utils, compat, shader

def clamp(val, minv, maxv):
	return min(max(val, minv), maxv)

# The export cannot set these flags from the material (animated and unknown ones). Taken from the "ldo_flags" property, which the importer sets
UNSHOWN_MATERIAL_FLAGS = ldo.Material.FLAG_5 | ldo.Material.FLAG_ANIMATED | 0x0400 | 0x0800 | 0x1000

DEFAULT_BASE_COLOR = (0.8, 0.8, 0.8, 1.0) # Principled BSDF, Blender 3.x and 4.x

def color_to_bytes(color): # RGB 0-1 -> RGBA 0-255
	return tuple(round(clamp(c, 0.0, 1.0) * 255) for c in color[:3]) + (255,)

def bsdf_alpha(bsdf):
	"""Returns (alpha, uses_texture_alpha) of a Principled BSDF.
	Alpha unlinked                                     -> (its value, False)
	Alpha linked to an Image Texture                   -> (1.0, True)
	Alpha linked to a Math node (Multiply) that takes
	an Image Texture's alpha and a constant            -> (the constant, True)
	Anything else, e.g. the importer's "Alpha Clip"    -> (1.0, False). Alpha tested, the material stays opaque
	"""
	alpha_input = bsdf.inputs["Alpha"]
	if not alpha_input.is_linked:
		return alpha_input.default_value, False
	node = alpha_input.links[0].from_node
	if node.bl_idname == "ShaderNodeTexImage":
		return 1.0, True
	if node.bl_idname == "ShaderNodeMath" and node.operation == 'MULTIPLY':
		linked = [socket for socket in node.inputs[:2] if socket.is_linked]
		constants = [socket.default_value for socket in node.inputs[:2] if not socket.is_linked]
		if len(linked) == 1 and linked[0].links[0].from_node.bl_idname == "ShaderNodeTexImage":
			return constants[0], True
	return 1.0, False

def image_base_name(image):
	"""Texture name as stored in the game, which is the file name without extension"""
	if image.filepath:
		name = bpy.path.basename(image.filepath) # Real file name, never has a Blender suffix
	else:
		name = utils.remove_dot_suffix(image.name) # e.g. 'wood.dds.001'
	return os.path.splitext(name)[0]

def principled_material_fields(mtl):
	"""Fields of a material whose Surface is a Principled BSDF. Materials imported by older versions, or made by hand.
	Returns (flags, color1, texture, specularity, emissive_strength, envmapcoeff, envmap)"""
	material_flags = 0

	material_color1 = None
	material_texture = None
	bsdf = mtl.node_tree.nodes["Principled BSDF"]
	color_input = bsdf.inputs["Base Color"]
	if len(color_input.links) <= 0:
		# Base Color untouched and no color flag is set, like imported materials without one
		if any(abs(value - default) > 1e-4 for value, default in zip(color_input.default_value, DEFAULT_BASE_COLOR)):
			material_flags |= ldo.Material.FLAG_COLORED1
			material_color1 = color_to_bytes(color_input.default_value)
	else:
		color_input = color_input.links[0].from_node
		if color_input.bl_idname == "ShaderNodeMixRGB": # Color and texture
			material_flags |= ldo.Material.FLAG_COLORED1
			material_flags |= ldo.Material.FLAG_TEXTURED
			pure_color_input = color_input.inputs["Color2"].links[0].from_node
			texture_input    = color_input.inputs["Color1"].links[0].from_node
			col1 = pure_color_input.outputs["Color"].default_value
			material_color1  = color_to_bytes(col1)
			material_texture = image_base_name(texture_input.image)
		elif color_input.bl_idname == "ShaderNodeRGB": # Just color
			material_flags |= ldo.Material.FLAG_COLORED1
			col1 = color_input.outputs["Color"].default_value
			material_color1 = color_to_bytes(col1)
		elif color_input.bl_idname == "ShaderNodeTexImage": # Texture without a color
			material_flags  |= ldo.Material.FLAG_TEXTURED
			material_texture = image_base_name(color_input.image)
	# FLAG_TRANSPARENT is set if the texture's alpha is used, or if the alpha is below 1.
	# The alpha below 1 is written as the alpha of color1. Without a color, color1 becomes white
	alpha, uses_texture_alpha = bsdf_alpha(bsdf)
	alpha_byte = round(clamp(alpha, 0.0, 1.0) * 255)
	if uses_texture_alpha or alpha_byte < 255:
		material_flags |= ldo.Material.FLAG_TRANSPARENT
	if alpha_byte < 255:
		material_flags |= ldo.Material.FLAG_COLORED1
		material_color1 = (material_color1 or (255, 255, 255, 255))[:3] + (alpha_byte,)

	# color x strength is the emission the shader produces. Defaults are black x 1 (Blender 3.x) and white x 0 (4.x)
	# The format stores one brightness, so a colored emission is exported as its brightest channel
	material_emissive_strength = None
	emission_color = compat.bsdf_input(bsdf, "Emission").default_value
	emission = max(emission_color[:3]) * bsdf.inputs["Emission Strength"].default_value
	if emission > 0.01:
		material_flags |= ldo.Material.FLAG_EMISSIVE
		material_emissive_strength = emission

	material_envmap = None
	material_envmapcoeff = None
	spec_input = bsdf.inputs["Roughness"]
	if spec_input.links is not None and len(spec_input.links) > 0:
		spec_input = spec_input.links[0]
		if spec_input is not None:
			spec_input = spec_input.from_node
			if spec_input.bl_idname == "ShaderNodeTexImage":
				material_flags |= ldo.Material.FLAG_ENVMAP
				material_envmap = image_base_name(spec_input.image)
				material_envmapcoeff = compat.bsdf_input(bsdf, "Specular").default_value

	material_specularity = None
	if material_flags & ldo.Material.FLAG_ENVMAP:
		material_flags |= ldo.Material.FLAG_SPECULAR
		material_specularity = 10.0
	return (material_flags, material_color1, material_texture, material_specularity,
			material_emissive_strength, material_envmapcoeff, material_envmap)

def get_mt_shader_material_fields(node):
	"""Fields of a material whose Surface is the MadTracks Shader. Values are read from its inputs, links are ignored,
	except for the Image Texture on Texture and the Environment Texture on Reflection Map, see shader.py.
	Returns (flags, color1, texture, specularity, emissive_strength, envmapcoeff, envmap)"""
	inputs = node.inputs
	flags = 0
	color1 = texture = specularity = emissive_strength = envmapcoeff = envmap = None
	if shader.is_on(inputs["Use Color"]):
		flags |= ldo.Material.FLAG_COLORED1
		color1 = color_to_bytes(inputs["Color"].default_value)
	texture_node = shader.texture_node(node)
	if texture_node is not None and texture_node.image is not None:
		flags |= ldo.Material.FLAG_TEXTURED
		texture = image_base_name(texture_node.image)
	# FLAG_TRANSPARENT is set by Alpha Blend+Cut, or by an alpha below 1. Like a Principled BSDF, the alpha below 1
	# is written as the alpha of color1. Without a color, color1 becomes white
	alpha_byte = round(clamp(inputs["Alpha"].default_value, 0.0, 1.0) * 255)
	if shader.is_on(inputs["Alpha Blend+Cut"]) or alpha_byte < 255:
		flags |= ldo.Material.FLAG_TRANSPARENT
	if alpha_byte < 255:
		flags |= ldo.Material.FLAG_COLORED1
		color1 = (color1 or (255, 255, 255, 255))[:3] + (alpha_byte,)
	if inputs["Emission Strength"].default_value > 0.0:
		flags |= ldo.Material.FLAG_EMISSIVE
		emissive_strength = inputs["Emission Strength"].default_value
	if inputs["Highlight Exponent"].default_value > 0.0:
		flags |= ldo.Material.FLAG_SPECULAR
		specularity = inputs["Highlight Exponent"].default_value
	environment_node = shader.reflection_map_node(node)
	if environment_node is not None and environment_node.image is not None:
		flags |= ldo.Material.FLAG_ENVMAP
		envmap = image_base_name(environment_node.image)
		envmapcoeff = inputs["Reflection Strength"].default_value
	return flags, color1, texture, specularity, emissive_strength, envmapcoeff, envmap

def is_particle(object):
	"""Empty that stands for a particle mesh of the original version, see import_ldo.py"""
	return object.data is None and "ldo_particle_file" in object

def object_materials(object, old_version):
	"""The materials of an object, in slot order. A particle has one, stored in a custom property"""
	if is_particle(object):
		material = object.get("ldo_particle_material")
		return [material] if old_version and isinstance(material, bpy.types.Material) else []
	return [slot.material for slot in object.material_slots]

def split_uv_seams(me):
	"""Splits the mesh where neighbouring faces have different UVs, so every vertex has exactly one UV per map.
	The seams are found with numpy on the loop data; the split itself is bmesh's (C code)"""
	if not me.uv_layers or not me.polygons:
		return
	loop_count = len(me.loops)
	vertex = np.empty(loop_count, dtype=np.int64)
	me.loops.foreach_get("vertex_index", vertex)
	edge = np.empty(loop_count, dtype=np.int64)
	me.loops.foreach_get("edge_index", edge)
	loop_start = np.empty(len(me.polygons), dtype=np.int64)
	me.polygons.foreach_get("loop_start", loop_start)
	loop_total = np.empty(len(me.polygons), dtype=np.int64)
	me.polygons.foreach_get("loop_total", loop_total)
	next_loop = np.arange(1, loop_count + 1) # Next corner of the same face
	next_loop[loop_start + loop_total - 1] = loop_start

	uvs = []
	for layer in me.uv_layers:
		uv = np.empty(loop_count * 2, dtype=np.float32)
		layer.data.foreach_get("uv", uv)
		uvs.append(uv.reshape(-1, 2))
	uv = np.hstack(uvs)

	# An edge between two faces has one loop in each. Loop a runs from vertex[a] to vertex[next_loop[a]]
	order = np.argsort(edge, kind="stable")
	sorted_edges = edge[order]
	first = np.flatnonzero(np.r_[True, sorted_edges[1:] != sorted_edges[:-1]])
	counts = np.diff(np.r_[first, loop_count])
	pairs = first[counts == 2]
	a, b = order[pairs], order[pairs + 1]
	# Compare the UVs of both faces at the same vertex, also if a face has the opposite winding
	same_direction = (vertex[a] == vertex[b])[:, None]
	b_at_start = np.where(same_direction, uv[b], uv[next_loop[b]])
	b_at_end = np.where(same_direction, uv[next_loop[b]], uv[b])
	is_seam = (uv[a] != b_at_start).any(axis=1) | (uv[next_loop[a]] != b_at_end).any(axis=1)
	seams = sorted_edges[pairs][is_seam]
	if len(seams) == 0:
		return

	bm = bmesh.new()
	bm.from_mesh(me)
	bm.edges.ensure_lookup_table()
	bmesh.ops.split_edges(bm, edges=[bm.edges[i] for i in seams])
	bm.to_mesh(me)
	bm.free()

def calculate_bounds(points):
	"""Bounding sphere (center x, y, z, radius) around points, a numpy array of shape (vertex count, 3) in game axes.
	Like the original files, the center is the middle of the bounding box and the radius is the distance to the farthest point plus 0.1%"""
	if not len(points):
		return mathutils.Vector((0.0, 0.0, 0.0, 0.0))
	center = (points.min(0) + points.max(0)) / 2
	radius = np.sqrt(((points - center) ** 2).sum(1).max()) * 1.001
	return mathutils.Vector((*center, radius))

def atomic_bounds(hierarchy_root, mesh_points):
	"""Bounding sphere around all meshes of an atomic, with the node transforms applied. mesh_points maps each mesh_ID to its points"""
	world_points = []
	def walk(node, parent_matrix):
		matrix = parent_matrix @ node.translation if node.translation is not None else parent_matrix
		if node.child_ID in mesh_points:
			m = np.array(matrix)
			world_points.append(mesh_points[node.child_ID] @ m[:3, :3].T + m[:3, 3])
		for child in node.children:
			walk(child, matrix)
	walk(hierarchy_root, mathutils.Matrix())
	return calculate_bounds(np.concatenate(world_points) if world_points else np.zeros((0, 3)))

class LDOExport:
	@staticmethod
	def from_scene(root_collection, old_version=False):
		scene = bpy.context.scene
		
		if len(root_collection.objects) != 0:
			raise Exception("Root collection must strictly contain only child collections to be exported as atomics")
		
		object_name = utils.remove_dot_suffix(root_collection.name)
		atomics = []
		for atomic_collection in root_collection.children:
			ldo.debug_print("LDO: Reading Atomic " + atomic_collection.name)
			
			if len(atomic_collection.children) != 0:
				raise Exception("Atomic collection must strictly contain only child objects to be exported as meshes")
			# Particle emitters (empties from the original version) are written in the old version only. Steam dropped them
			particles = [o for o in atomic_collection.objects if is_particle(o)]
			if not any(o.data is not None for o in atomic_collection.objects) and not (old_version and particles):
				if old_version:
					raise Exception(f"'{atomic_collection.name}' has no meshes or particles, which the old version cannot store")
				ldo.debug_print("LDO: " + atomic_collection.name + " has no geometry, writing an end_of_file stub")
				atomics.append(ldo.Atomic(1, 0, mathutils.Vector((0.0, 0.0, 0.0, 0.0)), [], [], None))
				continue

			# Gather all materials. Particle materials come last, like in the original files
			atomic_materials = []
			material_dict = {} # Full Blender material name -> index in atomic_materials
			for object in [o for o in atomic_collection.objects if not is_particle(o)] + particles:
				ldo.debug_print("LDO: Reading materials of object '" + object.name + "'")

				if object.data is not None and len(object.material_slots) <= 0:
					raise Exception("Mesh must have at least one material assigned to it")

				for mtl in object_materials(object, old_version):
					if mtl is None:
						continue
					if mtl.name in material_dict:
						continue
					# Material not saved already, add it

					material_name = mtl.name # Suffix is removed below, if the name stays unique
					group_node = shader.find_mt_shader_node(mtl)
					fields = get_mt_shader_material_fields(group_node) if group_node is not None else principled_material_fields(mtl)
					(material_flags, material_color1, material_texture, material_specularity,
					 material_emissive_strength, material_envmapcoeff, material_envmap) = fields
					
					stored_flags = mtl.get("ldo_flags")
					if stored_flags is not None:
						material_flags |= stored_flags & UNSHOWN_MATERIAL_FLAGS
					# The old version stores the name of the animation. For a material from Steam, that is the object name
					material_animation = mtl.get("ldo_animation", object_name) if material_flags & ldo.Material.FLAG_ANIMATED else None

					material = ldo.Material(material_name, material_flags,
											material_color1, None, #FLAG_COLORED2 is unused, so color2 is never set
											material_specularity, material_texture,
											material_emissive_strength, material_envmapcoeff,
											material_envmap, material_animation)
					
					material_dict[mtl.name] = len(atomic_materials)
					atomic_materials.append(material)
			
			# Remove Blender's '.001' suffixes, unless two materials of the atomic would end up with the same name
			short_names = [utils.remove_dot_suffix(material.name) for material in atomic_materials]
			for material, short_name in zip(atomic_materials, short_names):
				if short_names.count(short_name) == 1:
					material.name = short_name
			
			# Gather all meshes of atomic
			atomic_meshes = []
			mesh_id_dict = {}
			mesh_points = {} # Vertex positions in game axes, for the bounds
			for object in atomic_collection.objects:
				ldo.debug_print("LDO: Reading mesh of object '" + object.name + "'")
				meOriginal = object.data
				
				if meOriginal is None: # Skip dummies
					continue
				
				# Work on a copy, split along UV seams and triangulated. A vertex of the ldo has exactly one UV per map
				me = bpy.data.meshes.new_from_object(object)
				me.name = object.data.name + "_uv_split"
				object.data = me
				split_uv_seams(me)
				bpy.context.view_layer.update() # The object uses a new mesh now. Without this update, the normal transfer below gives wrong normals

				bpy.context.view_layer.objects.active = object # For applying the modifier below
				
				# Copy original normals back
				compat.set_auto_smooth(me, True)
				object_normal_transfer_source = bpy.data.objects.new(object.name + "_normal_transfer", meOriginal)
				object_normal_transfer_source.matrix_local = object.matrix_local
				data_xfer_modifier = object.modifiers.new(name="", type="DATA_TRANSFER")
				data_xfer_modifier.object = object_normal_transfer_source
				data_xfer_modifier.use_loop_data = True
				data_xfer_modifier.data_types_loops = {"CUSTOM_NORMAL"}
				data_xfer_modifier.loop_mapping = "TOPOLOGY"
				data_xfer_modifier.use_object_transform = False # Both meshes are identical. With transforms, a parented object would get rotated normals, as the helper object has no parent
				bpy.ops.object.modifier_apply(modifier=data_xfer_modifier.name)
				bpy.ops.object.select_all(action="DESELECT")
				object_normal_transfer_source.data = None
				bpy.data.objects.remove(object_normal_transfer_source)
				
				# LDO supports only triangles. After the normal transfer, as that needs the faces of the original
				if any(poly.loop_total > 3 for poly in me.polygons):
					triangulate_modifier = object.modifiers.new(name="", type="TRIANGULATE")
					triangulate_modifier.keep_custom_normals = True
					bpy.ops.object.modifier_apply(modifier=triangulate_modifier.name)
				compat.calc_split_normals(me)
				
				# In order to export the vertices correctly, it is required to undo any transformation to them
				# The transformations get applied later on by the hierarchy
				object_matrix_backup = object.matrix_world.copy()
				if object.data is not None:
					object.matrix_world = mathutils.Matrix()
				
				bm = bmesh.new()
				bm.from_mesh(me, face_normals=False)
				bm.verts.ensure_lookup_table()
				# Convert axis back
				bmesh.ops.transform(bm, matrix=ldo.inverse_axis_conversion_matrix, space=object.matrix_world, verts=bm.verts)
				
				mesh_vertex_format = []
				ldo.Mesh.add_vertex_format(mesh_vertex_format, "Vertex")
				ldo.Mesh.add_vertex_format(mesh_vertex_format, "Normal")
				
				num_vertex_color_layers = len(bm.loops.layers.color)
				if num_vertex_color_layers:
					if num_vertex_color_layers >= 2:
						raise Exception("Only one color layer is supported by .ldo format")
					ldo.Mesh.add_vertex_format(mesh_vertex_format, "Color")
				
				num_uv_layers = len(bm.loops.layers.uv)
				if num_uv_layers > 4:
					raise Exception("A maximum of 4 uv layers is supported by .ldo format")
				for layer_num in range(num_uv_layers):
					ldo.Mesh.add_vertex_format(mesh_vertex_format, "Textcoord{}uv".format(layer_num))
				
				vertex_groups = []
				for iv, vertex in enumerate(bm.verts):
					grp = ldo.VertexGroup([])
					grp.set_value("Vertex", mesh_vertex_format, vertex.co)
					
					# Take a corner of a face with area, because zero-area faces have no valid normal
					link_loop = next((loop for loop in vertex.link_loops if loop.face.calc_area() > 1e-12), vertex.link_loops[0])
					original_normal = me.loops[link_loop.index].normal
					grp.set_value("Normal", mesh_vertex_format, ldo.inverse_axis_conversion_matrix @ original_normal)
						
					if num_vertex_color_layers: # vertex color
						color_layer = bm.loops.layers.color.active
						color = link_loop[color_layer]
						grp.set_value("Color", mesh_vertex_format, color)
						
					for layer_num in range(num_uv_layers): # uv
						uv_layer = bm.loops.layers.uv[layer_num]
						uv = link_loop[uv_layer].uv
						grp.set_value("Textcoord{}uv".format(layer_num), mesh_vertex_format, (uv.x, 1.0 - uv.y))
					
					vertex_groups.append(grp)
				
				# Map material slots to materials of the atomic
				slot_materials = []
				for slot in object.material_slots:
					slot_materials.append(material_dict.get(slot.material.name) if slot.material is not None else None)
				
				index_group_dict = {}
				for poly in me.polygons:
					indices = [poly.vertices[0], poly.vertices[1], poly.vertices[2]]
					material_index = slot_materials[poly.material_index]
					if material_index is None:
						raise Exception("Mesh '" + object.name + "' has faces without a material")
					if material_index not in index_group_dict:
						index_group_dict[material_index] = ldo.IndexGroup(material_index, [])
					index_group_dict[material_index].indices.append(indices)
				index_groups = [index_group_dict[idm] for idm in sorted(index_group_dict)]
				
				# Meshes with a reflection map or an animated transparent material (water, halos) are not lightmapped.
				# Like the game files, except GER_Eau_High (Steam) and Uk_Golf_Fountain
				animated_transparent = ldo.Material.FLAG_ANIMATED | ldo.Material.FLAG_TRANSPARENT
				mesh_flags = len(mesh_vertex_format)
				if not any(atomic_materials[idm].flags & ldo.Material.FLAG_ENVMAP
						   or atomic_materials[idm].flags & animated_transparent == animated_transparent
						   for idm in index_group_dict):
					mesh_flags |= ldo.Mesh.FLAG_LIGHTMAPPED
				if "ldo_flags" in meOriginal: # Imported meshes keep their original flags, because the rule above has exceptions
					mesh_flags = len(mesh_vertex_format) | (meOriginal["ldo_flags"] & ~0xFF)
				
				object.matrix_world = object_matrix_backup
				points = np.array([vertex.co for vertex in bm.verts], dtype=np.float64).reshape(-1, 3)
				ldo_mesh = ldo.Mesh(mesh_flags, calculate_bounds(points), -1, mesh_vertex_format, vertex_groups, index_groups)
				mesh_id_dict[object.name] = ldo_mesh
				mesh_points[object.name] = points
				atomic_meshes.append(ldo_mesh)
				bm.free()
				object.data = meOriginal
				bpy.data.meshes.remove(me)
			
			if old_version:
				for particle in particles: # No geometry, no node
					atomic_meshes.append(ldo.Mesh(ldo.Mesh.FLAG_PARTICLE, mathutils.Vector((0.0, 0.0, 0.0, 0.0)), 0, [], [], [], particle["ldo_particle_file"]))

			### Setup hierarchy ###
			hierarchy_root = ldo.Node(0, None, 0, 0, "No Name", [])
			hierarchy_dict = { 0: hierarchy_root }
			
			child_nodes = []
			current_mesh_index = 1
			
			for ob in atomic_collection.objects:
				def export_node(parent, object):
					nonlocal current_mesh_index
					ldo.debug_print("LDO: Setting up hierarchy for object '" + object.name + "'")
					me = object.data
					
					child_node_flags = 0
					
					child_loc = mathutils.Matrix(object.matrix_local)
					child_translation, child_rotation, child_scale = child_loc.decompose()
					child_node_translation = None
					if (   child_translation.length >= 0.001 
						or child_rotation != mathutils.Quaternion((1,0,0,0))
						or child_scale != mathutils.Vector((1,1,1))):
						ldo.debug_print("LDO: Saving matrix of object " + object.name)
						child_node_flags |= 0x0080
						if me is None:
							child_node_translation = ldo.inverse_axis_conversion_matrix @ child_loc
						else:
							child_node_translation = ldo.inverse_axis_conversion_matrix @ child_loc @ ldo.axis_conversion_matrix

					child_node_child_ID = current_mesh_index
					child_node_parent_ID = 0 # parent is root by default
					if object.parent is not None:
						child_node_parent_ID = parent.child_ID # parent is another object
					
					child_node_node_name = utils.remove_dot_suffix(object.name)
					child_node_children = []
					
					child_node = ldo.Node(child_node_flags, child_node_translation,
										  child_node_child_ID, child_node_parent_ID,
										  child_node_node_name, child_node_children)
					
					
					parent.children.append(child_node)
					if object.name in mesh_id_dict: # Dummies are not meshes
						mesh_id_dict[object.name].mesh_ID = current_mesh_index
						
					hierarchy_dict[current_mesh_index] = child_node
					current_mesh_index += 1
					
					for child in object.children:
						export_node(child_node, child)
				
				if ob.parent is None and not is_particle(ob):
					export_node(hierarchy_root, ob)
			
			bounds = atomic_bounds(hierarchy_root, {mesh_id_dict[name].mesh_ID: points for name, points in mesh_points.items()})
			atomics.append(ldo.Atomic(0, atomic_collection.get("ldo_is_animated", 0), bounds, atomic_materials, atomic_meshes, hierarchy_root))
	
		versions = (1, 2, 1, 2) if old_version else (1, 3, 2, 3) # object, atomic, mesh, material
		return ldo.Object(object_name, *versions, atomics)

def export_ldo_file(path, root_collection, old_version=False):
	time_start = time.perf_counter()
	ldo_export = LDOExport.from_scene(root_collection, old_version)
	ldo.debug_print("LDO: Converting from scene done after {0:.4f}s".format(time.perf_counter() - time_start))
	ldo.write_file(path, ldo_export)
	ldo.debug_print("LDO: Writing to file done after {0:.4f}s".format(time.perf_counter() - time_start))
