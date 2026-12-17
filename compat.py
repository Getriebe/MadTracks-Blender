# SPDX-License-Identifier: GPL-3.0-or-later
def bsdf_input(bsdf, name):
	renamed = {"Specular": "Specular IOR Level", "Emission": "Emission Color"}  # Blender 4.0
	return bsdf.inputs[name] if name in bsdf.inputs else bsdf.inputs[renamed[name]]

def set_auto_smooth(mesh, value=True):
	if hasattr(mesh, "use_auto_smooth"):      # removed in 4.1
		mesh.use_auto_smooth = value

def calc_split_normals(mesh):
	if hasattr(mesh, "calc_normals_split"):   # removed in 4.1 (always available now)
		mesh.calc_normals_split()

def set_transparent(mtl):
	"""Depth-correct (dithered) transparency"""
	if hasattr(mtl, "surface_render_method"):  # Blender 4.2+ (EEVEE Next)
		mtl.surface_render_method = 'DITHERED'
	else:
		mtl.blend_method = 'HASHED'
		mtl.shadow_method = 'HASHED'
	mtl.show_transparent_back = False          # don't draw back faces over front faces

def has_transparent_settings(mtl):
	"""Whether set_transparent() was applied"""
	if hasattr(mtl, "surface_render_method"):
		method_set = mtl.surface_render_method == 'DITHERED'
	else:
		method_set = mtl.blend_method == 'HASHED' and mtl.shadow_method == 'HASHED'
	return method_set and not mtl.show_transparent_back

def new_group_socket(group, name, in_out, socket_type):
	"""Adds an input or output to a node group. NodeSocketFloatFactor is a float with the subtype FACTOR in Blender 4"""
	if hasattr(group, "interface"):              # Blender 4.0
		subtype = None
		if socket_type == "NodeSocketFloatFactor":
			socket_type, subtype = "NodeSocketFloat", 'FACTOR'
		socket = group.interface.new_socket(name, in_out=in_out, socket_type=socket_type)
		if subtype is not None:
			socket.subtype = subtype
		return socket
	return (group.inputs if in_out == 'INPUT' else group.outputs).new(socket_type, name)

def group_inputs(group):
	"""{name: interface socket} of the inputs of a node group"""
	if hasattr(group, "interface"):              # Blender 4.0
		return {item.name: item for item in group.interface.items_tree if item.item_type == 'SOCKET' and item.in_out == 'INPUT'}
	return {socket.name: socket for socket in group.inputs}
