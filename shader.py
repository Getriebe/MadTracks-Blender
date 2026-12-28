# SPDX-License-Identifier: GPL-3.0-or-later
"""The "MadTracks Shader" node group. Its inputs are the material fields of the .ldo format, so the
Surface panel of a material shows them directly. Images can't be group inputs, so the Image Texture and
the Environment Texture stay outside the group, connected to "Texture" and "Reflection Map" while they have an image."""
import bpy
from bpy.app.handlers import persistent

from . import compat

GROUP_NAME = "MadTracks Shader"
GROUP_PROPERTY = "madtracks_shader" # Marks the group, so a renamed one is still found. The value is the version
GROUP_VERSION = 1 # Raise it when the inputs or nodes change, so files with the previous group get a new one

# name, socket type, default, minimum, description. A factor is from 0 to 1.
# On/off inputs are factors too, 0 or 1. A checkbox input would render as off in Blender 3.4. The MadTracks Material panel
# shows them as checkboxes
INPUTS = (
	("Color",               "NodeSocketColor",       (1.0, 1.0, 1.0, 1.0), None, "color1, multiplied with the texture"),
	("Use Color",           "NodeSocketFloatFactor", 1.0,                  None, "FLAG_COLORED1. Off writes no color"),
	("Texture",             "NodeSocketColor",       (1.0, 1.0, 1.0, 1.0), None, "Connect an Image Texture, its image is the texture"),
	("Texture Alpha",       "NodeSocketFloatFactor", 1.0,                  None, "Connect the Alpha of the Image Texture"),
	("Alpha",               "NodeSocketFloatFactor", 1.0,                  None, "Alpha of color1. Below 1 also writes FLAG_TRANSPARENT, like Alpha Blend+Cut on"),
	("Alpha Blend+Cut",     "NodeSocketFloatFactor", 0.0,                  None, "FLAG_TRANSPARENT. On blends with alpha x texture alpha and cuts out alpha 0, off is opaque. Alpha below 1 turns it on too"),
	("Emission Strength",   "NodeSocketFloat",       0.0,                  0.0,  "emissive_strength, the texture glows with it. Above 0 writes FLAG_EMISSIVE"),
	("Highlight Exponent",  "NodeSocketFloat",       0.0,                  0.0,  "specularity, the Phong exponent of the sun's highlight. 0 is off, the game files use 10"),
	("Reflection Map",      "NodeSocketColor",       (0.0, 0.0, 0.0, 1.0), None, "Connect an Environment Texture (Mirror Ball projection, Vector from Texture Coordinate > Reflection)"),
	("Reflection Strength", "NodeSocketFloat",       0.15,                 0.0,  "envmapcoeff, how strongly the reflection map is added"),
	("Lightmap",            "NodeSocketColor",       (1.0, 1.0, 1.0, 1.0), None, "Connect a lightmap texture of the level. Multiplies the color, not exported"),
)

# Names of the image nodes, to find them while they aren't connected
TEXTURE_NODE_NAME = "MadTracks Texture"
REFLECTION_MAP_NODE_NAME = "MadTracks Reflection Map"

# Alpha below this is written as a byte below 255
OPAQUE_ALPHA = 254.5 / 255.0

# Direction towards the sun, for the highlight. From above, front right. The game takes it from the level's light
SUN_DIRECTION = (0.408, -0.408, 0.816)

def is_on(socket):
	"""Value of an on/off input. Above 0.5 is on, also when it was slid in the Surface panel"""
	return socket.default_value > 0.5

def set_on(socket, on):
	"""Of a group node, or the default of the group"""
	socket.default_value = 1.0 if on else 0.0

def is_mt_shader_group(node_tree):
	return node_tree is not None and node_tree.get(GROUP_PROPERTY) is not None

def get_or_build_mt_shader_group():
	"""The group of this version, built if the file has none"""
	for group in bpy.data.node_groups:
		if group.get(GROUP_PROPERTY) == GROUP_VERSION:
			return group
	return build_mt_shader_group()

def build_mt_shader_group():
	group = bpy.data.node_groups.new(GROUP_NAME, 'ShaderNodeTree')
	group[GROUP_PROPERTY] = GROUP_VERSION
	for name, socket_type, default, minimum, description in INPUTS:
		socket = compat.new_group_socket(group, name, 'INPUT', socket_type)
		socket.default_value = default
		socket.description = description
		if socket_type == "NodeSocketFloatFactor":
			socket.min_value, socket.max_value = 0.0, 1.0
		elif minimum is not None:
			socket.min_value = minimum
	compat.new_group_socket(group, "Shader", 'OUTPUT', "NodeSocketShader")

	nodes, links = group.nodes, group.links
	group_in = nodes.new("NodeGroupInput")
	group_out = nodes.new("NodeGroupOutput")
	inputs = group_in.outputs

	def math(operation, a, b, c=None, location=(0, 0)):
		"""Math node. Each operand is a socket to link or a constant"""
		node = nodes.new("ShaderNodeMath")
		node.operation = operation
		node.location = location
		for socket, value in zip(node.inputs, (a, b, c)):
			if isinstance(value, bpy.types.NodeSocket):
				links.new(socket, value)
			elif value is not None:
				socket.default_value = value
		return node.outputs[0]

	# Base color. Texture x color x lightmap, white if the color is off
	color = nodes.new("ShaderNodeMixRGB")
	color.location = (-400, 400)
	color.inputs["Color1"].default_value = (1.0, 1.0, 1.0, 1.0)
	links.new(color.inputs["Fac"], inputs["Use Color"])
	links.new(color.inputs["Color2"], inputs["Color"])
	base = nodes.new("ShaderNodeMixRGB")
	base.location = (-200, 400)
	base.blend_type = 'MULTIPLY'
	base.inputs["Fac"].default_value = 1.0
	links.new(base.inputs["Color1"], color.outputs["Color"])
	links.new(base.inputs["Color2"], inputs["Texture"])
	lit = nodes.new("ShaderNodeMixRGB")
	lit.location = (0, 400)
	lit.blend_type = 'MULTIPLY'
	lit.inputs["Fac"].default_value = 1.0
	links.new(lit.inputs["Color1"], base.outputs["Color"])
	links.new(lit.inputs["Color2"], inputs["Lightmap"])

	# Alpha. Like the game, FLAG_TRANSPARENT blends with alpha x texture alpha and cuts out alpha 0, else the material is opaque.
	# FLAG_TRANSPARENT is set by Alpha Blend+Cut, or by an alpha below 1, which the export writes with the flag
	below_one = math('LESS_THAN', inputs["Alpha"], OPAQUE_ALPHA, location=(-600, -200))
	use_blend = math('MAXIMUM', inputs["Alpha Blend+Cut"], below_one, location=(-400, -200))
	blended = math('MULTIPLY', inputs["Alpha"], inputs["Texture Alpha"], location=(-600, -50))
	# use_blend ? blended : 1, as (blended - 1) * use_blend + 1
	alpha = math('MULTIPLY_ADD', math('SUBTRACT', blended, 1.0, location=(-400, -50)), use_blend, 1.0, location=(-200, -50))
	
	bsdf = nodes.new("ShaderNodeBsdfPrincipled")
	bsdf.location = (200, 200)
	links.new(bsdf.inputs["Base Color"], lit.outputs["Color"])
	links.new(bsdf.inputs["Alpha"], alpha)
	# No Blender specular. It reflects the whole world with Fresnel, the game only has the sun's highlight below
	compat.bsdf_input(bsdf, "Specular").default_value = 0.0
	bsdf.inputs["Roughness"].default_value = 1.0
	# Without a lightmap the game computes texture x (lighting x color + strength), so the texture glows without the color
	links.new(compat.bsdf_input(bsdf, "Emission"), inputs["Texture"])
	links.new(bsdf.inputs["Emission Strength"], inputs["Emission Strength"])
	
	# Highlight. The game adds pow(max(0, dot(reflected view, sun)), exponent) of the sun's color, unlit,
	# masked by the texture alpha. On if the exponent is above 0
	geometry = nodes.new("ShaderNodeNewGeometry")
	geometry.location = (-900, -600)
	sun = nodes.new("ShaderNodeNormal")
	sun.label = "Sun Direction"
	sun.location = (-900, -800)
	sun.outputs["Normal"].default_value = SUN_DIRECTION
	def vector_math(operation, a, b, location):
		node = nodes.new("ShaderNodeVectorMath")
		node.operation = operation
		node.location = location
		for socket, value in zip(node.inputs, (a, b)):
			if isinstance(value, bpy.types.NodeSocket):
				links.new(socket, value)
			elif value is not None:
				socket.default_value = value
		return node.outputs["Value"] if operation == 'DOT_PRODUCT' else node.outputs["Vector"]
	view = vector_math('SCALE', geometry.outputs["Incoming"], None, location=(-700, -600))
	view.node.inputs["Scale"].default_value = -1.0
	reflected = vector_math('REFLECT', view, geometry.outputs["Normal"], location=(-500, -600))
	facing = vector_math('DOT_PRODUCT', reflected, sun.outputs["Normal"], location=(-300, -600))
	phong = math('POWER', math('MAXIMUM', facing, 0.0, location=(-100, -600)), inputs["Highlight Exponent"], location=(100, -600))
	highlight_on = math('GREATER_THAN', inputs["Highlight Exponent"], 0.0, location=(-100, -800))
	mask = math('MULTIPLY', highlight_on, inputs["Texture Alpha"], location=(100, -800))
	highlight = nodes.new("ShaderNodeEmission")
	highlight.location = (450, -600)
	links.new(highlight.inputs["Strength"], math('MULTIPLY', math('MULTIPLY', phong, mask, location=(300, -700)), alpha, location=(300, -850)))
	
	# Reflection map. The game adds it on top of the lit color, unlit and without Fresnel, then blends with the alpha
	reflection = nodes.new("ShaderNodeEmission")
	reflection.location = (450, -350)
	links.new(reflection.inputs["Color"], inputs["Reflection Map"])
	links.new(reflection.inputs["Strength"], math('MULTIPLY', inputs["Reflection Strength"], alpha, location=(300, -450)))
	
	add_reflection = nodes.new("ShaderNodeAddShader")
	add_reflection.location = (650, 0)
	links.new(add_reflection.inputs[0], bsdf.outputs["BSDF"])
	links.new(add_reflection.inputs[1], reflection.outputs["Emission"])
	add_highlight = nodes.new("ShaderNodeAddShader")
	add_highlight.location = (850, 0)
	links.new(add_highlight.inputs[0], add_reflection.outputs["Shader"])
	links.new(add_highlight.inputs[1], highlight.outputs["Emission"])
	links.new(group_out.inputs["Shader"], add_highlight.outputs["Shader"])
	group_in.location = (-1100, 0)
	group_out.location = (1050, 0)
	return group

def setup_mt_material(mtl):
	"""Replaces the nodes of the material with the MadTracks Shader and sets the material settings it needs.
	The texture and reflection map nodes are always there, but only connected and exported with an image.
	Returns the group node"""
	mtl.use_nodes = True
	nodes, links = mtl.node_tree.nodes, mtl.node_tree.links
	nodes.clear()
	output = nodes.new("ShaderNodeOutputMaterial")
	output.location = (300, 0)
	node = nodes.new("ShaderNodeGroup")
	node.node_tree = get_or_build_mt_shader_group()
	node.width = 240
	links.new(output.inputs["Surface"], node.outputs["Shader"])
	add_texture_node(mtl, node)
	add_reflection_map_node(mtl, node)
	apply_settings(mtl)
	return node

def apply_settings(mtl):
	"""The same settings for every material. Dithered or hashed also draws opaque materials correctly"""
	mtl.use_backface_culling = True
	compat.set_transparent(mtl)

def has_settings(mtl):
	return mtl.use_backface_culling and compat.has_transparent_settings(mtl)

def add_texture_node(mtl, node):
	texture = mtl.node_tree.nodes.new("ShaderNodeTexImage")
	texture.name = texture.label = TEXTURE_NODE_NAME
	texture.location = (-350, 150)
	return texture

def add_reflection_map_node(mtl, node):
	"""The reflection textures are mirror ball images, looked up with the reflected view direction"""
	nodes, links = mtl.node_tree.nodes, mtl.node_tree.links
	coordinates = nodes.new("ShaderNodeTexCoord")
	coordinates.location = (-550, -250)
	environment = nodes.new("ShaderNodeTexEnvironment")
	environment.name = environment.label = REFLECTION_MAP_NODE_NAME
	environment.projection = 'MIRROR_BALL'
	environment.location = (-350, -200)
	links.new(environment.inputs["Vector"], coordinates.outputs["Reflection"])
	return environment

def find_image_node(node, input_name, node_type, node_name):
	"""The node of node_type connected to an input of the group node. If nothing is connected, the one named node_name.
	None if it was removed by hand"""
	socket = node.inputs[input_name]
	image_node = socket.links[0].from_node if socket.is_linked else node.id_data.nodes.get(node_name)
	return image_node if image_node is not None and image_node.bl_idname == node_type else None

def texture_node(node):
	"""The Image Texture for the Texture input of the group node"""
	return find_image_node(node, "Texture", "ShaderNodeTexImage", TEXTURE_NODE_NAME)

def reflection_map_node(node):
	"""The Environment Texture for the Reflection Map input of the group node"""
	return find_image_node(node, "Reflection Map", "ShaderNodeTexEnvironment", REFLECTION_MAP_NODE_NAME)

def correct_image_node_links(mtl):
	"""Connects the image nodes that have an image and disconnects the others. Blender draws a node without an image
	as magenta or black, while an input without a node has a neutral default"""
	node = find_mt_shader_node(mtl)
	if node is None:
		return
	links = mtl.node_tree.links
	for image_node, node_name, outputs in (
			(texture_node(node), TEXTURE_NODE_NAME, {"Texture": "Color", "Texture Alpha": "Alpha"}),
			(reflection_map_node(node), REFLECTION_MAP_NODE_NAME, {"Reflection Map": "Color"})):
		if image_node is None:
			continue
		connected = node.inputs[next(iter(outputs))].is_linked
		if connected == (image_node.image is not None):
			continue
		for input_name, output_name in outputs.items():
			socket = node.inputs[input_name]
			if not connected and not socket.is_linked:
				links.new(socket, image_node.outputs[output_name])
			elif connected and socket.is_linked and socket.links[0].from_node == image_node:
				links.remove(socket.links[0])
		image_node.name = node_name # To find it again, also if it was added by hand

@persistent
def correct_changed_image_node_links(scene, depsgraph):
	"""Handler for depsgraph_update_post, so it also runs when an image is picked or removed.
	Blender reports only the node tree and not the material, if the image node isn't connected"""
	node_trees = {update.id.original for update in depsgraph.updates if isinstance(update.id, bpy.types.ShaderNodeTree)}
	if not node_trees:
		return
	for mtl in bpy.data.materials:
		if mtl.library is None and mtl.node_tree in node_trees:
			correct_image_node_links(mtl)

def find_mt_shader_node(mtl):
	"""The MadTracks Shader connected to the Surface of the material, or None"""
	if mtl.node_tree is None:
		return None
	output = mtl.node_tree.get_output_node('ALL')
	if output is None or not output.inputs["Surface"].is_linked:
		return None
	node = output.inputs["Surface"].links[0].from_node
	return node if node.bl_idname == "ShaderNodeGroup" and is_mt_shader_group(node.node_tree) else None
