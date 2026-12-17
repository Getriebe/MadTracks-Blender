# SPDX-License-Identifier: GPL-3.0-or-later
import mathutils
import io, os

from dataclasses import dataclass
from typing import List, Tuple

from . import utils

from bpy_extras.io_utils import axis_conversion

axis_conversion_matrix = axis_conversion(from_forward="Z", from_up="Y", to_forward="-Y", to_up="Z").to_4x4()
inverse_axis_conversion_matrix = axis_conversion_matrix.inverted()

DEBUG = False # Set to True for verbose console output while developing

def debug_print(*args):
    if DEBUG:
        print(args)

@dataclass
class Material:
	FLAG_COLORED1   	= 0b0000_0001
	FLAG_COLORED2   	= 0b0000_0010 # Unused. Set in no game file, ignored by the importer and exporter
	FLAG_REFLECTIVE 	= 0b0000_0100
	FLAG_TEXTURED   	= 0b0000_1000
	FLAG_5  			= 0b0001_0000
	FLAG_TRANSPARENT	= 0b0010_0000 # Alpha blend and cut (at 0). The export also sets it for an alpha of color1 below 1
	FLAG_EMISSIVE   	= 0b0100_0000
	FLAG_REFLECTMAP 	= 0b1000_0000
	FLAG_ANIMATED   	= 0x0100
	
	name				: str
	flags   			: int
	color1  			: Tuple[int]	  # FLAG_COLORED1, RGBA 0-255
	color2  			: Tuple[int]	  # FLAG_COLORED2, RGBA 0-255
	reflectivity		: float 		  # FLAG_REFLECTIVE, Phong exponent of the sun's highlight (not a reflection strength)
	texture 			: str   		  # FLAG_TEXTURED
	emissive_strength   : float 		  # FLAG_EMISSIVE
	specularity 		: float 		  # FLAG_REFLECTMAP, how strongly specmap is added (not a highlight)
	specmap 			: str   		  # FLAG_REFLECTMAP, reflection texture
	animation   		: str = None	  # FLAG_ANIMATED, only stored in old version
	
@dataclass
class VertexGroup:
	vertex_data 	: List[float]
	
	@staticmethod
	def __calculate_offset(name, format_specifier_list):
		offset_dict = {}
		offset = 0
		# Vertex data is stored in the order of the specifiers, which is not always ascending
		for format_specifier in format_specifier_list:
			format = Mesh.FormatList[format_specifier]
			offset_dict[format[2]] = (offset, format[1])
			offset += format[1]
		if name not in offset_dict:
			raise Exception("Offset for requested data invalid")
		return offset_dict[name]
	
	# Set certain value according to the format
	def get_value(self, name, format_specifier_list):
		offset, count = VertexGroup.__calculate_offset(name, format_specifier_list)
		if name != "Color":
			return mathutils.Vector( (self.vertex_data[offset+i] for i in range(count)) )
		else: # Color
			return mathutils.Color([self.vertex_data[offset+i]/255.0 for i in range(3)])
	
	# Get certain value according to the format
	def set_value(self, name, format_specifier_list, value):
		offset, count = VertexGroup.__calculate_offset(name, format_specifier_list)
		
		missing = offset + count - len(self.vertex_data)
		self.vertex_data.extend([0.0] * max(missing, 0))

		if name != "Color":
			for i in range(count):
				self.vertex_data[offset+i] = value[i]
		else: # Color
			for i in range(3):
				self.vertex_data[offset+i] = int(value[i]*255)
			self.vertex_data[offset+3] = 255
	
@dataclass
class IndexGroup:
	material_index  : int
	indices 		: List[List[int]]
	
@dataclass
class Mesh:
	MASK_FORMATCOUNT	= 0x00FF # Equals the number of vertex format specifiers
	FLAG_LIGHTMAPPED	= 0x0100 # Without it, a mesh never has lightmap UVs
	FLAG_PARTICLE   	= 0x0800 # Only in old version
	
	flags   			: int # First byte contains number of format specifiers, bytes after are flags.
	bounds  			: mathutils.Vector
	mesh_ID 			: int
	vertex_format   	: List[int]
	vertex_groups   	: List[VertexGroup]
	index_groups		: List[IndexGroup]
	particle_file   	: str = None # FLAG_PARTICLE, such a mesh has no geometry
	
	FormatList = [
	#    Size  Count Name
		(4,    3,   "Vertex"),
		(4,    3,   "Normal"),
		(1,    4,   "Color"),
		(4,    1,   "Textcoord0u"),
		(4,    1,   "Textcoord1u"),
		(4,    1,   "Textcoord2u"),
		(4,    1,   "Textcoord3u"),
		(4,    2,   "Textcoord0uv"),
		(4,    2,   "Textcoord1uv"),
		(4,    2,   "Textcoord2uv"),
		(4,    2,   "Textcoord3uv"),
		(4,    3,   "Textcoord0uvw"), # W is unused, see docs/ldo.md
		(4,    3,   "Textcoord1uvw"),
		(4,    3,   "Textcoord2uvw"),
		(4,    3,   "Textcoord3uvw"),
		(4,    3,   "Tangent"),
		(4,    3,   "Binormal")
	]
	
	@staticmethod
	def calculate_num_faces(indexGroups):
		num_faces = 0
		for indexGroup in indexGroups:
			num_faces += len(indexGroup.indices)
		return num_faces
	
	# Calculate the size of the vertex groups using the format specified
	@staticmethod
	def calculate_vertex_group_size(format_specifier_list):
		vertex_group_size = 0
		for format_specifier in format_specifier_list:
			if format_specifier >= len(Mesh.FormatList):
				raise Exception("Unknown format specifier")
			
			format = Mesh.FormatList[format_specifier]
			vertex_group_size += format[0] * format[1]
		return vertex_group_size
	
	@staticmethod
	def get_format(name):
		for format in Mesh.FormatList:
			if format[2] == name:
				return format
		raise Exception("Unknown format name")
	
	def has_vertex_data(self, name):
		format_index = Mesh.FormatList.index(Mesh.get_format(name))
		return True if format_index in self.vertex_format else False
	
	@staticmethod
	def add_vertex_format(vertex_format, name):
		vertex_format.append(Mesh.FormatList.index(Mesh.get_format(name)))
		
	
@dataclass
class Node:
	MASK_NAMELENGTH 	= 0b0011_1111
	MASK_TRANSLATETYPE  = 0b1100_0000
	
	flags   	: int
	translation : mathutils.Matrix
	child_ID	: int
	parent_ID   : int
	node_name   : str
	
	children	: List
	
@dataclass
class Atomic:
	end_of_file 	: int
	is_animated     : int
	bounds  		: mathutils.Vector
	materials   	: List[Material]
	meshes  		: List[Mesh]
	hierarchy   	: Node
	
@dataclass
class Object:
	object_name 	: str
	
	object_version  : int
	atomic_version  : int
	mesh_version	: int
	material_version: int
	
	atomics 		: List[Atomic]
	
	def is_old_version(self): # For original Mad Tracks release
		return (self.atomic_version == 2 and self.mesh_version == 1 and self.material_version == 2)

def read_file(path):
	with open(path, "rb") as f:
		file = io.BytesIO(f.read())
	return read(file, os.path.splitext(os.path.basename(path))[0])

def write_file(path, object):
	file = io.BytesIO() # Build in memory, so a failed export never leaves an incomplete .ldo
	write(file, object)
	with open(path, "wb") as f:
		f.write(file.getvalue())

def read(file, object_name=""):
	object_version, atomic_version, mesh_version, material_version = utils.read_u8(file, 4)
	old_version = (atomic_version, mesh_version, material_version) == (2, 1, 2)
	atomic_count = utils.read_u32(file) if old_version else utils.read_u16(file)
	atomics = [_read_atomic(file, old_version) for _ in range(atomic_count)]
	return Object(object_name, object_version, atomic_version, mesh_version, material_version, atomics)

def write(file, object):
	old_version = object.is_old_version()
	utils.write_u8(file, (object.object_version, object.atomic_version, object.mesh_version, object.material_version))
	if old_version:
		utils.write_u32(file, len(object.atomics))
	else:
		utils.write_u16(file, len(object.atomics))
	for atomic in object.atomics:
		_write_atomic(file, atomic, old_version)

### Atomic ###

def _read_atomic(file, old_version):
	end_of_file = 0
	is_animated = 0
	if old_version:
		mesh_count, material_count = utils.read_u32(file, 2)
	else:
		mesh_count, material_count = utils.read_u16(file, 2)
		end_of_file = utils.read_u8(file)
		if end_of_file != 0: # No geometry, nothing follows despite the counts
			return Atomic(end_of_file, is_animated, mathutils.Vector((0, 0, 0, 0)), [], [], None)
		is_animated = utils.read_u8(file)
	
	bounds = utils.read_vector4(file)
	if old_version:
		is_animated = utils.read_u8(file)
	
	materials = [_read_material(file, old_version) for _ in range(material_count)]
	meshes = [_read_mesh(file, old_version) for _ in range(mesh_count)]
	hierarchy = _read_node(file)
	return Atomic(end_of_file, is_animated, bounds, materials, meshes, hierarchy)

def _write_atomic(file, atomic, old_version):
	if old_version:
		utils.write_u32(file, (len(atomic.meshes), len(atomic.materials)))
	elif atomic.end_of_file != 0:
		utils.write_u16(file, (1, 1)) # All known files without geometry state one mesh and material
		utils.write_u8(file, atomic.end_of_file)
		return
	else:
		utils.write_u16(file, (len(atomic.meshes), len(atomic.materials)))
		utils.write_u8(file, (0, atomic.is_animated))
	
	utils.write_vector4(file, atomic.bounds)
	if old_version:
		utils.write_u8(file, atomic.is_animated)
	
	for material in atomic.materials:
		_write_material(file, material, old_version)
	for mesh in atomic.meshes:
		_write_mesh(file, mesh, old_version)
	_write_node(file, atomic.hierarchy)

### Material ###

def _read_material(file, old_version):
	name = utils.read_string(file)
	flags = utils.read_u32(file)
	
	color1  			= utils.read_u8(file, 4)  if (flags & Material.FLAG_COLORED1) 	else None
	color2  			= utils.read_u8(file, 4)  if (flags & Material.FLAG_COLORED2) 	else None
	reflectivity		= utils.read_float(file)  if (flags & Material.FLAG_REFLECTIVE) else None
	texture 			= utils.read_string(file) if (flags & Material.FLAG_TEXTURED) 	else None
	emissive_strength   = utils.read_float(file)  if (flags & Material.FLAG_EMISSIVE) 	else None
	specularity 		= utils.read_float(file)  if (flags & Material.FLAG_REFLECTMAP) else None
	specmap 			= utils.read_string(file) if (flags & Material.FLAG_REFLECTMAP) else None
	# The new version finds the animation by material name instead
	animation   		= utils.read_string(file) if (old_version and flags & Material.FLAG_ANIMATED) else None
	
	return Material(name, flags, color1, color2, reflectivity, texture, emissive_strength, specularity, specmap, animation)

def _write_material(file, material, old_version):
	flags = material.flags
	utils.write_string(file, material.name)
	utils.write_u32(file, flags)
	if flags & Material.FLAG_COLORED1:
		utils.write_u8(file, material.color1)
	if flags & Material.FLAG_COLORED2:
		utils.write_u8(file, material.color2)
	if flags & Material.FLAG_REFLECTIVE:
		utils.write_float(file, material.reflectivity)
	if flags & Material.FLAG_TEXTURED:
		utils.write_string(file, material.texture)
	if flags & Material.FLAG_EMISSIVE:
		utils.write_float(file, material.emissive_strength)
	if flags & Material.FLAG_REFLECTMAP:
		utils.write_float(file, material.specularity)
		utils.write_string(file, material.specmap)
	if old_version and flags & Material.FLAG_ANIMATED:
		utils.write_string(file, material.animation)

### Mesh ###

def _read_mesh(file, old_version):
	vertex_groups_count, face_count, vertex_groups_size, flags = utils.read_u32(file, 4)
	bounds = utils.read_vector4(file)
	mesh_ID = utils.read_u32(file)
	
	if old_version and flags & Mesh.FLAG_PARTICLE: # No geometry, only refers to a particle file
		return Mesh(flags, bounds, mesh_ID, [], [], [], utils.read_string(file))
	
	vertex_format_count = utils.read_u8(file)
	vertex_format = [utils.read_u8(file) for _ in range(vertex_format_count)]
	if vertex_groups_size != Mesh.calculate_vertex_group_size(vertex_format):
		raise Exception("Size of vertex groups specified does not match actual size")
	
	vertex_groups = [_read_vertex_group(file, vertex_format) for _ in range(vertex_groups_count)]
	
	index_groups_count = utils.read_u32(file)
	index_groups = [_read_index_group(file, old_version) for _ in range(index_groups_count)]
	if face_count != Mesh.calculate_num_faces(index_groups):
		raise Exception("Number of faces specified in mesh does not match number of faces read")
	
	return Mesh(flags, bounds, mesh_ID, vertex_format, vertex_groups, index_groups)

def _write_mesh(file, mesh, old_version):
	if old_version and mesh.particle_file is not None:
		utils.write_u32(file, (0, 0, 0, mesh.flags))
		utils.write_vector4(file, mesh.bounds)
		utils.write_u32(file, mesh.mesh_ID)
		utils.write_string(file, mesh.particle_file)
		return
	
	num_faces = Mesh.calculate_num_faces(mesh.index_groups)
	vertex_groups_size = Mesh.calculate_vertex_group_size(mesh.vertex_format)
	utils.write_u32(file, (len(mesh.vertex_groups), num_faces, vertex_groups_size, mesh.flags))
	utils.write_vector4(file, mesh.bounds)
	utils.write_u32(file, mesh.mesh_ID)
	utils.write_u8(file, len(mesh.vertex_format))
	for vertex_format_specifier in mesh.vertex_format:
		utils.write_u8(file, vertex_format_specifier)
	
	for vertex_group in mesh.vertex_groups:
		_write_vertex_group(file, vertex_group, mesh.vertex_format)
	
	utils.write_u32(file, len(mesh.index_groups))
	for index_group in mesh.index_groups:
		_write_index_group(file, index_group, old_version)

def _read_vertex_group(file, format_specifier_list):
	vertex_data = []
	for format_specifier in format_specifier_list:
		format = Mesh.FormatList[format_specifier]
		if format[2] == "Color":
			vertex_data.extend(utils.read_u8(file, 4))
		else:
			vertex_data.extend(utils.read_float(file, format[1]))
	return VertexGroup(vertex_data)

def _write_vertex_group(file, vertex_group, format_specifier_list):
	data_pointer = 0
	for format_specifier in format_specifier_list:
		format = Mesh.FormatList[format_specifier]
		values = vertex_group.vertex_data[data_pointer:data_pointer + format[1]]
		if format[2] == "Color": # Bytes, not floats
			utils.write_u8(file, values)
		else:
			utils.write_float(file, values)
		data_pointer += format[1]

def _read_index_group(file, old_version):
	material_index, index_count = utils.read_u32(file, 2)
	read_func = utils.read_u32 if old_version else utils.read_u16
	indices = [list(read_func(file, 3)) for _ in range(index_count)]
	return IndexGroup(material_index, indices)

def _write_index_group(file, index_group, old_version):
	utils.write_u32(file, (index_group.material_index, len(index_group.indices)))
	write_func = utils.write_u32 if old_version else utils.write_u16
	for indices in index_group.indices:
		write_func(file, (indices[0], indices[1], indices[2]))

### Node ###

def _read_node(file):
	flags, child_count = utils.read_u8(file, 2)
	
	translate_type = flags & Node.MASK_TRANSLATETYPE
	if translate_type == 0x0040:
		translation = mathutils.Matrix.Translation(utils.read_vector3(file))
	elif translate_type == 0x0080:
		translation = utils.read_matrix_4x4(file)
	else:
		translation = mathutils.Matrix.Translation((0, 0, 0))
	
	child_ID, parent_ID = utils.read_u32(file, 2)
	name_len = flags & Node.MASK_NAMELENGTH
	node_name = utils.read_string(file, name_len) if name_len > 0 else "No Name"
	children = [_read_node(file) for _ in range(child_count)]
	return Node(flags, translation, child_ID, parent_ID, node_name, children)

def _write_node(file, node):
	name = "" if node.node_name == "No Name" else node.node_name
	if len(name) > Node.MASK_NAMELENGTH:
		raise Exception("Name '{}' is too long to fit in flags of hierarchy node".format(name))
	flags = (node.flags & ~Node.MASK_NAMELENGTH) | len(name)
	utils.write_u8(file, (flags, len(node.children)))
	
	translate_type = flags & Node.MASK_TRANSLATETYPE
	if translate_type == 0x0040:
		utils.write_vector3(file, node.translation.to_translation())
	elif translate_type == 0x0080:
		utils.write_matrix_4x4(file, node.translation)
	
	utils.write_u32(file, (node.child_ID, node.parent_ID))
	if name:
		utils.write_string(file, name, extra=False)
	for child in node.children:
		_write_node(file, child)
