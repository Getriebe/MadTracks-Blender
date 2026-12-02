# SPDX-License-Identifier: GPL-3.0-or-later
import bpy, bmesh, mathutils
import time, os

from . import ldo, utils, compat

def clamp(val, minv, maxv):
	return min(max(val, minv), maxv)

def color_to_bytes(color): # RGB 0-1 -> RGBA 0-255
	return tuple(round(clamp(c, 0.0, 1.0) * 255) for c in color[:3]) + (255,)

def image_base_name(image):
	"""Texture name as stored in the game: file name without extension"""
	if image.filepath:
		name = bpy.path.basename(image.filepath) # Real file name, never has a Blender suffix
	else:
		name = utils.remove_dot_suffix(image.name) # e.g. 'wood.dds.001'
	return os.path.splitext(name)[0]

def calculate_bounds(objects):
	if not isinstance(objects, bpy.types.bpy_prop_collection):
		objects = [objects]
	points = []
	for obj in objects:
		if obj.data is not None:
			points.extend([obj.matrix_world @ vertex.co for vertex in obj.data.vertices])
	if not points:
		return mathutils.Vector((0.0, 0.0, 0.0, 0.0))

	def get_center(list):
		return (max(list) + min(list)) / 2 if list else 0.0
	
	x, y, z = [[point[i] for point in points] for i in range(3)]
	bounding_sphere_center = mathutils.Vector([get_center(axis) for axis in [x, y, z]]) if (x and y and z) else None
	bounding_sphere_radius = max(((point - bounding_sphere_center) for point in points)) if bounding_sphere_center else None
	sphere = bounding_sphere_center.to_4d()
	sphere.w = bounding_sphere_radius.length * 2.5
	return sphere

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
			if len(atomic_collection.objects) <= 0:
				raise Exception("Atomic collection must contain at least one mesh")
			
			# Gather all materials
			atomic_materials = []
			material_dict = {} # Full Blender material name -> index in atomic_materials
			for object in atomic_collection.objects:
				ldo.debug_print("LDO: Reading materials of object '" + object.name + "'")
				
				if object.data is not None and len(object.material_slots) <= 0:
					raise Exception("Mesh must have at least one material assigned to it")
				
				for slot in object.material_slots:
					mtl = slot.material
					if mtl is None:
						continue
					if mtl.name in material_dict:
						continue
					# Material not saved already, add it

					material_name = mtl.name # Suffix is removed below, if the name stays unique
					material_flags = 0
					
					material_color1 = None
					material_texture = None
					bsdf = mtl.node_tree.nodes["Principled BSDF"]
					color_input = bsdf.inputs["Base Color"]
					if len(color_input.links) <= 0:
						ldo.debug_print("LDO: Material {} has nodes not enabled".format(material_name))
						material_flags |= ldo.Material.FLAG_COLORED1
						col1 = color_input.default_value
						material_color1 = color_to_bytes(col1)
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
							# Alpha linked from a texture => blended and flag. "Alpha Clip" node => alpha test and no flag
							alpha_input = bsdf.inputs["Alpha"]
							if alpha_input.is_linked and alpha_input.links[0].from_node.bl_idname == "ShaderNodeTexImage":
								material_flags |= ldo.Material.FLAG_TRANSPARENT
						elif color_input.bl_idname == "ShaderNodeRGB": # Just color
							material_flags |= ldo.Material.FLAG_COLORED1
							col1 = color_input.outputs["Color"].default_value
							material_color1 = color_to_bytes(col1)
						elif color_input.bl_idname == "ShaderNodeTexImage":
							material_flags  |= ldo.Material.FLAG_COLORED1
							material_flags  |= ldo.Material.FLAG_TEXTURED
							material_color1  = (255, 255, 255, 255)
							material_texture = image_base_name(color_input.image)
					
					material_emissive_strength = None
					emissive_color = compat.bsdf_input(bsdf, "Emission")
					if emissive_color is not None:
						e_r, e_g, e_b, e_a = emissive_color.default_value
						if e_r > 0.01 or e_g > 0.01 or e_b > 0.01:
							material_flags |= ldo.Material.FLAG_EMISSIVE
							material_emissive_strength = e_r # TODO: Is this correct?
					
					material_specmap = None
					material_specularity = None
					spec_input = bsdf.inputs["Roughness"]
					if spec_input.links is not None and len(spec_input.links) > 0:
						spec_input = spec_input.links[0]
						if spec_input is not None:
							spec_input = spec_input.from_node
							if spec_input.bl_idname == "ShaderNodeTexImage":
								material_flags |= ldo.Material.FLAG_REFLECTMAP
								material_specmap = image_base_name(spec_input.image)
								material_specularity = compat.bsdf_input(bsdf, "Specular").default_value
					
					material_reflectivity = None
					if material_flags & ldo.Material.FLAG_REFLECTMAP:
						material_flags |= ldo.Material.FLAG_REFLECTIVE
						material_reflectivity = 10.0
					
					material = ldo.Material(material_name, material_flags,
											material_color1, None,
											material_reflectivity, material_texture,
											material_emissive_strength, material_specularity,
											material_specmap)
					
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
			for object in atomic_collection.objects:
				ldo.debug_print("LDO: Reading mesh of object '" + object.name + "'")
				meOriginal = object.data
				
				if meOriginal is None: # Skip dummies
					continue
				
				# Separate UV Islands
				me = bpy.data.meshes.new_from_object(object)
				object.data = me
				uv_split_copy_name = object.data.name + "_uv_split"
				me.name = uv_split_copy_name
				
				object.select_set(True)
				bpy.context.view_layer.objects.active = object
				bpy.ops.object.select_all(action="DESELECT")
				bpy.ops.object.mode_set(mode='EDIT')
				
				bm = bmesh.from_edit_mesh(me)
				old_seams = [e for e in bm.edges if e.seam]
				# unmark
				for e in old_seams:
					e.seam = False
				# mark seams from uv islands
				bpy.ops.uv.seams_from_islands()
				seams = [e for e in bm.edges if e.seam]
				# split on seams
				bmesh.ops.split_edges(bm, edges=seams)
				# re instate old seams.. could clear new seams.
				for e in old_seams:
					e.seam = True
				bmesh.update_edit_mesh(me)
				
				bpy.ops.object.mode_set(mode='OBJECT')
				
				# Copy original normals back
				compat.set_auto_smooth(me, True)
				object_normal_transfer_source = bpy.data.objects.new(object.name + "_normal_transfer", meOriginal)
				object_normal_transfer_source.matrix_local = object.matrix_local
				data_xfer_modifier = object.modifiers.new(name="", type="DATA_TRANSFER")
				data_xfer_modifier.object = object_normal_transfer_source
				data_xfer_modifier.use_loop_data = True
				data_xfer_modifier.data_types_loops = {"CUSTOM_NORMAL"}
				data_xfer_modifier.loop_mapping = "TOPOLOGY"
				bpy.ops.object.modifier_apply(modifier=data_xfer_modifier.name)
				bpy.ops.object.select_all(action="DESELECT")
				object_normal_transfer_source.data = None
				bpy.data.objects.remove(object_normal_transfer_source)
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
					
					link_loop = vertex.link_loops[0]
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
					if len(poly.vertices) > 3:
						raise Exception("ldo format only supports tris")
					
					indices = [poly.vertices[0], poly.vertices[1], poly.vertices[2]]
					material_index = slot_materials[poly.material_index]
					if material_index is None:
						raise Exception("Mesh '" + object.name + "' has faces without a material")
					if material_index not in index_group_dict:
						index_group_dict[material_index] = ldo.IndexGroup(material_index, [])
					index_group_dict[material_index].indices.append(indices)
				index_groups = [index_group_dict[idm] for idm in sorted(index_group_dict)]
				
				# Reflection-mapped meshes are not lightmapped
				mesh_flags = len(mesh_vertex_format)
				if not any(atomic_materials[idm].flags & ldo.Material.FLAG_REFLECTMAP for idm in index_group_dict):
					mesh_flags |= ldo.Mesh.FLAG_LIGHTMAPPED
				
				object.matrix_world = object_matrix_backup
				ldo_mesh = ldo.Mesh(mesh_flags, calculate_bounds(object), -1, mesh_vertex_format, vertex_groups, index_groups)
				mesh_id_dict[object.name] = ldo_mesh
				atomic_meshes.append(ldo_mesh)
				bm.free()
				object.data = meOriginal
				bpy.data.meshes.remove(me)
			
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
				
				if ob.parent is None:
					export_node(hierarchy_root, ob)
			
			atomics.append(ldo.Atomic(0, 0, calculate_bounds(atomic_collection.objects), atomic_materials, atomic_meshes, hierarchy_root))
	
		versions = (1, 2, 1, 2) if old_version else (1, 3, 2, 3) # object, atomic, mesh, material
		return ldo.Object(object_name, *versions, atomics)

def export_ldo_file(path, root_collection, old_version=False):
	time_start = time.perf_counter()
	ldo_export = LDOExport.from_scene(root_collection, old_version)
	ldo.debug_print("LDO: Converting from scene done after {0:.4f}s".format(time.perf_counter() - time_start))
	ldo.write_file(path, ldo_export)
	ldo.debug_print("LDO: Writing to file done after {0:.4f}s".format(time.perf_counter() - time_start))
