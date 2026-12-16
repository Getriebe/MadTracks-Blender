# SPDX-License-Identifier: GPL-3.0-or-later
import bpy, bmesh, mathutils
import time, os

from . import ldo, compat

def load_texture(texture_path, name):
	fullpath = os.path.join(texture_path, name)
	texture = None
	try:
		texture = bpy.data.images.load(fullpath + ".png", check_existing=True)
	except: # Texture png not found, fall back to dds
		texture = bpy.data.images.load(fullpath + ".dds", check_existing=True)
	return texture

class LDOImport:
	def __init__(self, ldo):
		self.ldo = ldo
	
	@staticmethod
	def from_file(path, version):
		return LDOImport(ldo.read_file(path))
	
	def add_to_scene(self, texture_path):
		scene = bpy.context.scene
		
		atomic_collection = bpy.data.collections.new(self.ldo.object_name)
		scene.collection.children.link(atomic_collection)
		
		for ida, atomic in enumerate(self.ldo.atomics):
			atomic_name = "Atomic " + str(ida)
			
			collection = bpy.data.collections.new(atomic_name)
			atomic_collection.children.link(collection)
			if atomic.is_animated:
				collection["ldo_is_animated"] = atomic.is_animated
			
			if atomic.hierarchy is None: # Atomic without geometry
				ldo.debug_print("LDO: {} of {} has no geometry".format(atomic_name, self.ldo.object_name))
				continue
			
			# Setup materials
			materials = []
			for material in atomic.materials:
				flags = material.flags
				name  = material.name
				
				# Reuse materials
				#if name in bpy.data.materials:
				#   materials.append(bpy.data.materials[name])
				
				mtl = bpy.data.materials.new(name)
				# The export cannot set animated and unknown flags from the material, so it restores them from here
				mtl["ldo_flags"] = flags
				if material.animation is not None:
					mtl["ldo_animation"] = material.animation
				mtl.use_nodes = True
				mtl.use_backface_culling = True
				bsdf = mtl.node_tree.nodes["Principled BSDF"]
				
				color = (255, 255, 255)
				if flags & ldo.Material.FLAG_COLORED2:
					color = material.color2
				elif flags & ldo.Material.FLAG_COLORED1:
					color = material.color1
				color_node = mtl.node_tree.nodes.new("ShaderNodeRGB")
				color_node.outputs["Color"].default_value = [color[0] / 255.0, color[1] / 255.0, color[2] / 255.0, 1.0]
				
				compat.bsdf_input(bsdf, "Roughness").default_value = 0.0
				compat.bsdf_input(bsdf, "Specular").default_value = 0.0
				alpha = material.color1[3] / 255.0 if flags & ldo.Material.FLAG_COLORED1 else 1.0
					
				if flags & ldo.Material.FLAG_TEXTURED: 
					texture_node = mtl.node_tree.nodes.new("ShaderNodeTexImage")
					texture_node.image = load_texture(texture_path, material.texture)
					
					mix_node = mtl.node_tree.nodes.new("ShaderNodeMixRGB")
					mix_node.blend_type = 'MULTIPLY'
					mtl.node_tree.links.new(bsdf.inputs["Base Color"], mix_node.outputs["Color"])
					if flags & ldo.Material.FLAG_TRANSPARENT: # Alpha blend, multiplied with the alpha of the color
						alpha_output = texture_node.outputs["Alpha"]
						if alpha < 1.0:
							multiply_node = mtl.node_tree.nodes.new("ShaderNodeMath")
							multiply_node.operation = 'MULTIPLY'
							mtl.node_tree.links.new(multiply_node.inputs[0], alpha_output)
							multiply_node.inputs[1].default_value = alpha
							alpha_output = multiply_node.outputs["Value"]
						mtl.node_tree.links.new(bsdf.inputs["Alpha"], alpha_output)
					else: # Alpha tested (decals)
						clip_node = mtl.node_tree.nodes.new("ShaderNodeMath")
						clip_node.name = clip_node.label = "Alpha Clip"
						clip_node.operation = 'GREATER_THAN'
						clip_node.inputs[1].default_value = 0.5
						mtl.node_tree.links.new(clip_node.inputs[0], texture_node.outputs["Alpha"])
						mtl.node_tree.links.new(bsdf.inputs["Alpha"], clip_node.outputs["Value"])
					compat.set_transparent(mtl)
					
					if flags & (ldo.Material.FLAG_COLORED1 | ldo.Material.FLAG_COLORED2):
						mtl.node_tree.links.new(mix_node.inputs["Color1"], texture_node.outputs["Color"])
						mtl.node_tree.links.new(mix_node.inputs["Color2"], color_node.outputs["Color"])
					else: # Texture without a color: linked directly, which the exporter writes without FLAG_COLORED1
						mtl.node_tree.nodes.remove(mix_node)
						mtl.node_tree.nodes.remove(color_node)
						mtl.node_tree.links.new(bsdf.inputs["Base Color"], texture_node.outputs["Color"])
				else:
					if flags & (ldo.Material.FLAG_COLORED1 | ldo.Material.FLAG_COLORED2):
						mtl.node_tree.links.new(bsdf.inputs["Base Color"], color_node.outputs["Color"])
					else: # Neither color nor texture: Base Color stays at Blender's default, which the exporter writes without a color
						mtl.node_tree.nodes.remove(color_node)
					if flags & ldo.Material.FLAG_TRANSPARENT or alpha < 1.0:
						bsdf.inputs["Alpha"].default_value = alpha
						compat.set_transparent(mtl)
				
				if flags & ldo.Material.FLAG_EMISSIVE:
					# White, as the color defaults to black in Blender 3.x. The exporter reads back color x strength
					compat.bsdf_input(bsdf, "Emission").default_value = (1.0, 1.0, 1.0, 1.0)
					bsdf.inputs["Emission Strength"].default_value = material.emissive_strength

				if flags & ldo.Material.FLAG_REFLECTMAP:
					compat.bsdf_input(bsdf, "Specular").default_value = material.specularity
					
					specmap_node = mtl.node_tree.nodes.new("ShaderNodeTexImage")
					specmap_node.image = load_texture(texture_path, material.specmap)
					mtl.node_tree.links.new(bsdf.inputs["Roughness"], specmap_node.outputs["Color"])
				
				materials.append(mtl)
				
			
			# Materials no triangle uses belong to the particle meshes of the original version
			used_material_indices = {g.material_index for mesh in atomic.meshes for g in mesh.index_groups}
			unused_materials = [mtl for i, mtl in enumerate(materials) if i not in used_material_indices]

			hierarchy_dict = { } # Map mesh_IDs to parent_ID, translation and name
			object_refs = { } # Map mesh_IDs to objects
			
			def enum_nodes(_node):
				hierarchy_dict[_node.child_ID] = [_node.parent_ID, _node.translation, _node.node_name]
				for node in _node.children:
					enum_nodes(node)
			enum_nodes(atomic.hierarchy)
			
			for idm, mesh in enumerate(atomic.meshes):
				if mesh.particle_file is not None:
					# Particle emitter (original version only). No geometry and no node. Kept as an empty so it can be exported again
					particle = bpy.data.objects.new("Particle " + os.path.splitext(mesh.particle_file)[0], None)
					particle.empty_display_type = 'SPHERE'
					particle.empty_display_size = 0.25
					particle["ldo_particle_file"] = mesh.particle_file
					if unused_materials:
						particle["ldo_particle_material"] = unused_materials.pop(0)
					collection.objects.link(particle)
					continue
				
				# Keep the name from the original game for nameless meshes. The exporter writes it back as an empty name
				object_name = "No Name"
				
				me = bpy.data.meshes.new("Mesh " + str(idm))
				me["ldo_atomic_index"] = ida # Needed to assign lightmaps
				me["ldo_mesh_index"] = idm
				me["ldo_flags"] = mesh.flags
				object = bpy.data.objects.new(object_name, me)
				
				bm = bmesh.new()
				bm.from_mesh(me)

				object_refs[mesh.mesh_ID] = object
				
				# Vertices & Normals
				if not mesh.has_vertex_data("Vertex"):
					raise Exception("Cannot import mesh without vertices")
					
				for vertex_group in mesh.vertex_groups:
					bm.verts.new(vertex_group.get_value("Vertex", mesh.vertex_format))
				bm.verts.ensure_lookup_table()
				compat.set_auto_smooth(me, True)
				
				# Indices / Faces & UV Maps
				has_uv_maps = []
				for i in range(4):
					uv_name = "Textcoord{}uv".format(i)
					if mesh.has_vertex_data(uv_name):
						has_uv_maps.append(uv_name)
					elif i == 0 and mesh.has_vertex_data("Textcoord0uvw"): # Some models store the base UVs as UVW, W is unused
						has_uv_maps.append("Textcoord0uvw")
				
				uv_maps = []
				for _ in has_uv_maps:
					uv_maps.append(bm.loops.layers.uv.new())
					
				for ig, index_group in enumerate(mesh.index_groups):
					object.data.materials.append(materials[index_group.material_index])
					for index_list in index_group.indices:
						indices = ( bm.verts[index_list[0]], 
									bm.verts[index_list[1]], 
									bm.verts[index_list[2]] )
						face = bm.faces.new(indices)
						face.smooth = True
						face.material_index = ig
						
						for uv_map_num in range(len(has_uv_maps)):
							for uv_loop in range(3):
								uv = mesh.vertex_groups[index_list[uv_loop]].get_value(has_uv_maps[uv_map_num], mesh.vertex_format)
								face.loops[uv_loop][uv_maps[uv_map_num]].uv = (uv.x, 1.0 - uv.y)
				
				# Convert axis
				bmesh.ops.transform(bm, matrix=ldo.axis_conversion_matrix, space=object.matrix_world, verts=bm.verts)
				
				bm.verts.ensure_lookup_table()  
				bm.to_mesh(me)
				bm.free()
				
				# Convert normals to Blender axes like the vertices
				if mesh.has_vertex_data("Normal"):
					# Zero-area faces have no valid normal and would spoil the custom normals of the faces around them
					zero_area = [polygon for polygon in me.polygons if polygon.area <= 1e-12]
					if zero_area:
						edge_indices = {key: index for index, key in enumerate(me.edge_keys)}
						for polygon in zero_area:
							for edge_key in polygon.edge_keys:
								me.edges[edge_indices[edge_key]].use_edge_sharp = True
					rotation = ldo.axis_conversion_matrix.to_3x3()
					me.normals_split_custom_set_from_vertices([(rotation @ vertex_group.get_value("Normal", mesh.vertex_format)).normalized()
															   for vertex_group in mesh.vertex_groups])
			
			# Parent objects and set names
			for child_ID, info in hierarchy_dict.items():
				parent_ID   = info[0]
				matrix  	= info[1]
				name		= info[2]
				
				if child_ID in object_refs: # Mesh associated with ID, set parent
					object   = object_refs[child_ID]
					if parent_ID != 0:
						parent = object_refs[parent_ID]
						parent.users_collection[0].objects.link(object)
						object.parent = parent
						object.matrix_local = ldo.axis_conversion_matrix @ matrix @ ldo.inverse_axis_conversion_matrix
					else: # Parent is the root
						collection.objects.link(object)
						object.matrix_local = matrix
					if name != "No Name":
						object.name = name
					
					ldo.debug_print("LDO: Parented mesh: child: {} parent: {} with name: {}".format(child_ID, parent_ID, name))
				
				else: # Create dummy as no mesh with ID exists
					if child_ID == 0 and parent_ID == 0: # Skip Root
						continue
					dummy = bpy.data.objects.new(name, None)
					dummy.empty_display_type = 'ARROWS'
					dummy.empty_display_size = 0.25
					dummy.show_name 		 = True
					
					if parent_ID != 0:
						parent = object_refs[parent_ID]
						parent.users_collection[0].objects.link(dummy)
						dummy.parent = parent
						# Use bpy.ops to ensure relative parenting
						#bpy.context.scene.objects.active = parent
						#bpy.ops.select_all(action="DESELECT")
						#dummy.select = True
						#bpy.ops.object.parent_set(keep_transform=True)
						#bpy.ops.select_all(action="DESELECT")
						dummy.matrix_local = ldo.axis_conversion_matrix @ matrix
					else:
						collection.objects.link(dummy)
						dummy.matrix_local = matrix
					
					# Add the dummy to the id <-> object database, in case the dummy has children
					if not child_ID in object_refs:
						object_refs[child_ID] = dummy
					
					ldo.debug_print("LDO: Created dummy: child: {} parent: {} with name: {}".format(child_ID, parent_ID, name))
		
		return atomic_collection
				
def import_ldo_file(path, texture_path, version=2):
	time_start = time.perf_counter()
	if not texture_path:
		texture_path = os.path.dirname(path) + "/../../../Graph/maps/High/"
	if not os.path.isdir(texture_path):
		raise Exception("No texture path was given and default not applicable")
		
	ldo_import = LDOImport.from_file(path, version)
	ldo.debug_print("LDO: Importing done after {0:.4f}s".format(time.perf_counter() - time_start))
	object_collection = ldo_import.add_to_scene(texture_path)
	ldo.debug_print("LDO: Adding to scene done after {0:.4f}s".format(time.perf_counter() - time_start))
	return object_collection