# SPDX-License-Identifier: GPL-3.0-or-later
import bpy
import os

from bpy.props import(
	BoolProperty,
	StringProperty,
	CollectionProperty,
	FloatProperty,
	FloatVectorProperty,
)

from bpy_extras.io_utils import(
	ImportHelper,
	ExportHelper,
)

from . import import_ldo, export_ldo, import_level, export_level, import_ldl, shader

def selected_files(operator):
	"""Paths picked in the file browser; falls back to the typed filename if nothing was multi-selected."""
	folder = os.path.dirname(operator.filepath)
	names = [f.name for f in operator.files if f.name] or [os.path.basename(operator.filepath)]
	return [os.path.join(folder, name) for name in names]

class OperatorImportLDO(bpy.types.Operator, ImportHelper):
	bl_idname   	= "import_scene.ldo"
	bl_description  = "Import Mad Tracks .ldo objects"
	bl_label		= "Mad Tracks object (.ldo)"
	bl_options  	= {'REGISTER', 'UNDO'}

	filename_ext	= ".ldo"
	filter_glob 	: StringProperty(default	 = "*.ldo",
									 options	 = {'HIDDEN'})
	
	files   		: CollectionProperty(type=bpy.types.OperatorFileListElement)
	
	filepath		: StringProperty(name   	 = "File Path",
									 description = "The file to import",
									 maxlen 	 = 512,
									 default	 = "",
									 options	 = {'HIDDEN'})
	
	image_directory : StringProperty(name   	 = "Texture Path",
									 description = "The folder to search for textures",
									 maxlen 	 = 512,
									 default	 = "",
									 subtype	 = 'DIR_PATH',
									 options	 = {'HIDDEN'})
									 
	def draw(self, context):
		layout = self.layout
		layout.prop(self, "image_directory")
	
	def execute(self, context):
		try:
			for file in selected_files(self):
				import_ldo.import_ldo_file(file, self.image_directory)
		except Exception as e:
			self.report({'ERROR'}, f"Mad Tracks: {e}")
			return {'CANCELLED'}
		return {'FINISHED'}

def menu_func_import_ldo(self, context):
	self.layout.operator(OperatorImportLDO.bl_idname, text="Mad Tracks object (.ldo)")
	
class OperatorExportLDO(bpy.types.Operator, ExportHelper):
	bl_idname   	= "export_scene.ldo"
	bl_description  = "Export Mad Tracks .ldo objects"
	bl_label		= "Mad Tracks object (.ldo)"
	bl_options  	= {'REGISTER', 'UNDO'}

	filename_ext	= ".ldo"
	filter_glob 	: StringProperty(default	 = "*.ldo",
									 options	 = {'HIDDEN'})
	
	filepath		: StringProperty(name   	 = "File Path",
									 description = "The file to export",
									 maxlen 	 = 512,
									 default	 = "",
									 options	 = {'HIDDEN'})
	
	old_version 	: BoolProperty  (name   	 = "Old version",
									 description = "Use version preceding Steam release",
									 default	 = False)
	
	def draw(self, context):
		layout = self.layout
		layout.prop(self, "old_version")
	
	def execute(self, context):
		try:
			export_ldo.export_ldo_file(self.filepath, context.collection, self.old_version)
		except Exception as e:
			self.report({'ERROR'}, f"Mad Tracks: {e}")
			return {'CANCELLED'}
		return {'FINISHED'}

def menu_func_export_ldo(self, context):
	self.layout.operator(OperatorExportLDO.bl_idname, text="Mad Tracks object (.ldo)")

class OperatorImportLevel(bpy.types.Operator, ImportHelper):
	bl_idname   	= "import_scene.mad_tracks_level"
	bl_description  = "Import Mad Tracks .ini levels"
	bl_label		= "Mad Tracks level (.ini)"
	bl_options  	= {'REGISTER', 'UNDO'}

	filename_ext	= ".ini"
	filter_glob 	: StringProperty(default	 = "*.ini",
									 options	 = {'HIDDEN'})
	
	files   		: CollectionProperty(type=bpy.types.OperatorFileListElement)
	
	filepath		: StringProperty(name   	 = "File Path",
									 description = "The file to import",
									 maxlen 	 = 512,
									 default	 = "",
									 options	 = {'HIDDEN'})
	
	image_directory : StringProperty(name   	 = "Texture Path",
									 description = "The folder to search for textures",
									 maxlen 	 = 512,
									 default	 = "",
									 subtype	 = 'DIR_PATH',
									 options	 = {'HIDDEN'})
	
	import_lightmap : BoolProperty(name 	   = "Import lightmap",
								   description = "Whether to import and apply lightmap",
								   default     = False,
								   options     = {'HIDDEN'})
	
	def draw(self, context):
		layout = self.layout
		layout.prop(self, "image_directory")
		layout.prop(self, "import_lightmap")
	
	def execute(self, context):
		try:
			for file in selected_files(self):
				level_collection = import_level.import_level_file(file, self.image_directory)
				if self.import_lightmap:
					level_name = os.path.splitext(os.path.basename(file))[0]
					lightmap_path = os.path.join(os.path.dirname(file), "..", "..", "Gfx", "Lightmaps", level_name + ".ldl")
					import_ldl.import_ldl_file(lightmap_path, level_collection)
		except Exception as e:
			self.report({'ERROR'}, f"Mad Tracks: {e}")
			return {'CANCELLED'}
		return {'FINISHED'}

def menu_func_import_level(self, context):
	self.layout.operator(OperatorImportLevel.bl_idname, text="Mad Tracks level (.ini)")
	
class OperatorExportLevel(bpy.types.Operator, ExportHelper):
	bl_idname   	= "export_scene.mad_tracks_level"
	bl_description  = "Export Mad Tracks .ini levels"
	bl_label		= "Mad Tracks level (.ini)"
	bl_options  	= {'REGISTER', 'UNDO'}

	filename_ext	= ".ini"
	filter_glob 	: StringProperty(default	 = "*.ini",
									 options	 = {'HIDDEN'})
	
	filepath		: StringProperty(name   	 = "File Path",
									 description = "The file to export",
									 maxlen 	 = 512,
									 default	 = "",
									 options	 = {'HIDDEN'})
	
	def draw(self, context):
		layout = self.layout
	
	def execute(self, context):
		try:
			export_level.export_level_file(self.filepath, context.collection)
		except Exception as e:
			self.report({'ERROR'}, f"Mad Tracks: {e}")
			return {'CANCELLED'}
		return {'FINISHED'}

def menu_func_export_level(self, context):
	self.layout.operator(OperatorExportLevel.bl_idname, text="Mad Tracks level (.ini)")

class OperatorNewMaterial(bpy.types.Operator):
	"""New material with the MadTracks Shader, whose inputs are the fields of a MadTracks .ldo material"""
	bl_idname   	= "material.madtracks_new"
	bl_label		= "New MadTracks Material"
	bl_options  	= {'REGISTER', 'UNDO'}
	
	@classmethod
	def poll(cls, context):
		obj = context.object
		return obj is not None and hasattr(obj.data, "materials")
	
	def execute(self, context):
		obj = context.object
		mtl = bpy.data.materials.new("Material")
		shader.setup_mt_material(mtl)
		if obj.material_slots:
			obj.active_material = mtl # Replaces the material of the active slot
		else:
			obj.data.materials.append(mtl)
		return {'FINISHED'}

def menu_func_new_material(self, context):
	self.layout.separator()
	self.layout.operator(OperatorNewMaterial.bl_idname, icon='MATERIAL')

# --- MadTracks Material panel ---
# Properties of the material that read and write the inputs of its MadTracks Shader, so they store nothing themselves.
# Unlike the Surface panel, they can have a checkbox in every Blender version and their own tooltip

def shader_input_property(input_name, prop, description, **options):
	"""prop is BoolProperty, FloatProperty or FloatVectorProperty (a color without alpha)"""
	default = next(entry[2] for entry in shader.INPUTS if entry[0] == input_name)
	def socket(mtl):
		node = shader.find_mt_shader_node(mtl)
		return node.inputs.get(input_name) if node is not None else None
	def get(mtl):
		s = socket(mtl)
		if prop is BoolProperty:
			return shader.is_on(s) if s is not None else default > 0.5
		if prop is FloatVectorProperty:
			return tuple(s.default_value[:3]) if s is not None else default[:3]
		return s.default_value if s is not None else default
	def set(mtl, value):
		s = socket(mtl)
		if s is None:
			return
		if prop is BoolProperty:
			shader.set_on(s, value)
		elif prop is FloatVectorProperty:
			s.default_value = tuple(value) + (1.0,)
		else:
			s.default_value = value
	if prop is FloatVectorProperty:
		options.update(size=3, subtype='COLOR', min=0.0, max=1.0, default=default[:3])
	elif prop is BoolProperty:
		options["default"] = default > 0.5
	else:
		options["default"] = default
	return prop(name=input_name, description=description, get=get, set=set, **options)

MATERIAL_PROPERTIES = {
	"madtracks_use_color": lambda: shader_input_property("Use Color", BoolProperty,
		"Writes color1 (FLAG_COLORED1). Off writes no color, the texture is used as it is"),
	"madtracks_color": lambda: shader_input_property("Color", FloatVectorProperty,
		"color1, multiplied with the texture. Most materials of the game have white"),
	"madtracks_alpha": lambda: shader_input_property("Alpha", FloatProperty,
		"Alpha of color1. Below 1 also writes FLAG_TRANSPARENT, like Alpha Blend+Cut on", min=0.0, max=1.0, subtype='FACTOR'),
	"madtracks_alpha_blend_cut": lambda: shader_input_property("Alpha Blend+Cut", BoolProperty,
		"FLAG_TRANSPARENT. On blends with alpha x texture alpha and cuts out alpha 0, like glass, water and cut out textures. "
		"Off is opaque, the game ignores the texture alpha then. An alpha below 1 also writes FLAG_TRANSPARENT"),
	"madtracks_emission_strength": lambda: shader_input_property("Emission Strength", FloatProperty,
		"emissive_strength (FLAG_EMISSIVE if above 0). The texture glows with this strength, without the color", min=0.0, soft_max=2.0),
	"madtracks_highlight_exponent": lambda: shader_input_property("Highlight Exponent", FloatProperty,
		"reflectivity (FLAG_REFLECTIVE if above 0). Phong exponent of the sun's highlight, higher is smaller and sharper. "
		"0 is off, the game files use 10. Masked by the texture alpha", min=0.0, soft_max=100.0),
	"madtracks_reflection_strength": lambda: shader_input_property("Reflection Strength", FloatProperty,
		"specularity. How strongly the reflection map is added on top, unlit. Mostly 0.15 in the game files", min=0.0, soft_max=1.0),
}

def register_properties():
	for name, make in MATERIAL_PROPERTIES.items():
		setattr(bpy.types.Material, name, make())

def unregister_properties():
	for name in MATERIAL_PROPERTIES:
		if hasattr(bpy.types.Material, name):
			delattr(bpy.types.Material, name)

class OperatorApplySettings(bpy.types.Operator):
	"""Backface culling, and the blend mode that draws transparency and cut out textures"""
	bl_idname   	= "material.madtracks_apply_settings"
	bl_label		= "Apply Material Settings"
	bl_options  	= {'REGISTER', 'UNDO', 'INTERNAL'}
	
	@classmethod
	def poll(cls, context):
		return context.material is not None
	
	def execute(self, context):
		shader.apply_settings(context.material)
		return {'FINISHED'}

class PanelMadTracksMaterial(bpy.types.Panel):
	"""The fields of a Mad Tracks material, for materials with the MadTracks Shader"""
	bl_label		= "MadTracks Material"
	bl_idname   	= "MATERIAL_PT_madtracks"
	bl_space_type   = 'PROPERTIES'
	bl_region_type  = 'WINDOW'
	bl_context  	= "material"
	
	@classmethod
	def poll(cls, context):
		return context.material is not None and shader.find_mt_shader_node(context.material) is not None
	
	def draw_image(self, layout, image_node, node_label):
		"""Image picker of the node. Without an image, the material is exported without it"""
		if image_node is None:
			layout.label(text=f"No {node_label} connected", icon='ERROR')
			return False
		layout.template_ID(image_node, "image", new="image.new", open="image.open")
		return image_node.image is not None
	
	def draw(self, context):
		layout = self.layout
		mtl = context.material
		node = shader.find_mt_shader_node(mtl)
		layout.use_property_split = True
		layout.use_property_decorate = False
		
		col = layout.column()
		col.prop(mtl, "madtracks_use_color", text="Use Color")
		sub = col.column()
		sub.active = mtl.madtracks_use_color
		sub.prop(mtl, "madtracks_color", text="Color")
		col.prop(mtl, "madtracks_alpha", text="Alpha")
		col.prop(mtl, "madtracks_alpha_blend_cut", text="Alpha Blend+Cut")
		
		layout.label(text="Texture")
		self.draw_image(layout, shader.texture_node(node), "Image Texture")
		
		col = layout.column()
		col.prop(mtl, "madtracks_emission_strength", text="Emission Strength")
		col.prop(mtl, "madtracks_highlight_exponent", text="Highlight Exponent")
		
		layout.label(text="Reflection Map")
		has_reflection = self.draw_image(layout, shader.reflection_map_node(node), "Environment Texture")
		sub = layout.column()
		sub.active = has_reflection
		sub.prop(mtl, "madtracks_reflection_strength", text="Reflection Strength")
		
		if not shader.has_settings(mtl):
			box = layout.box()
			box.label(text="Backface culling or blend mode differ", icon='INFO')
			box.operator(OperatorApplySettings.bl_idname)
