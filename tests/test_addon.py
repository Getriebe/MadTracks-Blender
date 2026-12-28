# SPDX-License-Identifier: GPL-3.0-or-later
"""Registering the add-on and building the release zip"""
import importlib, subprocess, sys, zipfile

import bpy
import pytest

from test_tools import REPO, addon

OPERATORS = [("import_scene", "ldo"), ("export_scene", "ldo"), ("import_scene", "mad_tracks_level"), ("export_scene", "mad_tracks_level"), ("material", "madtracks_new"), ("material", "madtracks_apply_settings")]

def operators_registered():
	return [hasattr(getattr(bpy.types, f"{category.upper()}_OT_{name}", None), "bl_rna") for category, name in OPERATORS]

def test_register_unregister_twice():
	for _ in range(2):
		addon.register()
		assert all(operators_registered())
		addon.unregister()
		assert not any(operators_registered())

def test_reload():
	"""Like F3 > Reload Scripts. __init__.py reloads all submodules"""
	importlib.reload(addon)
	addon.register()
	try:
		assert all(operators_registered())
	finally:
		addon.unregister()

@pytest.fixture(scope="module")
def release_zip():
	result = subprocess.run([sys.executable, str(REPO / "build.py")], capture_output=True, text=True)
	assert result.returncode == 0, result.stdout + result.stderr
	zips = sorted((REPO / "dist").glob("*.zip"), key=lambda p: p.stat().st_mtime)
	return zips[-1]

def test_zip_contents(release_zip):
	names = set(zipfile.ZipFile(release_zip).namelist())
	expected = {f"{REPO.name}/{p.name}" for p in REPO.glob("*.py") if p.name != "build.py"}
	expected |= {f"{REPO.name}/{name}" for name in ("LICENSE", "README.md", "blender_manifest.toml")}
	assert names == expected

@pytest.mark.skipif(bpy.app.version < (4, 2, 0), reason="Extensions exist since Blender 4.2")
def test_manifest_valid(release_zip):
	result = subprocess.run([bpy.app.binary_path, "--factory-startup", "--command", "extension", "validate", str(release_zip)],
							capture_output=True, text=True)
	assert result.returncode == 0, result.stdout + result.stderr

# --- MadTracks Material panel ---

@pytest.fixture
def registered():
	addon.register()
	yield
	addon.unregister()

@pytest.fixture
def madtracks_material():
	from io_scene_madtracks import shader
	mtl = bpy.data.materials.new("Panel")
	return mtl, shader.setup_mt_material(mtl)

def test_properties_write_the_group_inputs(registered, madtracks_material):
	from io_scene_madtracks import shader
	mtl, node = madtracks_material
	assert mtl.madtracks_use_color and tuple(mtl.madtracks_color) == pytest.approx((1.0, 1.0, 1.0))
	mtl.madtracks_use_color = False
	mtl.madtracks_alpha_blend_cut = True
	mtl.madtracks_color = (1.0, 0.5, 0.0)
	mtl.madtracks_highlight_exponent = 10.0
	assert not shader.is_on(node.inputs["Use Color"]) and shader.is_on(node.inputs["Alpha Blend+Cut"])
	assert tuple(node.inputs["Color"].default_value) == pytest.approx((1.0, 0.5, 0.0, 1.0))
	assert node.inputs["Highlight Exponent"].default_value == 10.0
	# And the other way round, so the panel and the Surface panel show the same
	node.inputs["Alpha"].default_value = 0.25
	assert mtl.madtracks_alpha == pytest.approx(0.25)

def test_toggles_are_factors(madtracks_material):
	"""Checkbox inputs would render as off in Blender 3.4. A value slid in the Surface panel counts as on above 0.5"""
	from io_scene_madtracks import shader
	node = madtracks_material[1]
	socket = node.inputs["Use Color"]
	assert socket.bl_idname == "NodeSocketFloatFactor" and socket.default_value == 1.0
	socket.default_value = 0.4
	assert not shader.is_on(socket)

def test_image_nodes_are_always_there(madtracks_material):
	"""So the panel always has an image picker. Without an image they are not exported"""
	from io_scene_madtracks import shader
	node = madtracks_material[1]
	texture, environment = shader.texture_node(node), shader.reflection_map_node(node)
	assert texture is not None and texture.image is None
	assert environment is not None and environment.image is None and environment.projection == 'MIRROR_BALL'

def test_image_nodes_are_connected_with_an_image(registered, madtracks_material):
	"""Without an image Blender draws them magenta or black. The handler reacts to picking and removing an image"""
	from io_scene_madtracks import shader
	mtl, node = madtracks_material
	mesh = bpy.data.meshes.new("Uses the material")
	mesh.materials.append(mtl)
	bpy.context.scene.collection.objects.link(bpy.data.objects.new("Uses the material", mesh))
	def connected():
		return [node.inputs[name].is_linked for name in ("Texture", "Texture Alpha", "Reflection Map")]
	bpy.context.view_layer.update() # Else the first image would be noticed because of the new object
	assert not any(connected())
	texture, environment = shader.texture_node(node), shader.reflection_map_node(node)
	image = bpy.data.images.new("Image", 4, 4)
	for texture_image, environment_image in ((image, None), (image, image), (None, image), (None, None)):
		texture.image, environment.image = texture_image, environment_image
		bpy.context.view_layer.update()
		assert connected() == [texture_image is not None, texture_image is not None, environment_image is not None]
		assert shader.texture_node(node) == texture and shader.reflection_map_node(node) == environment

def test_empty_image_nodes_of_older_files_are_disconnected(registered, madtracks_material):
	"""They were always connected and had no special name. Another node on the input stays"""
	from io_scene_madtracks import shader
	mtl, node = madtracks_material
	nodes, links = mtl.node_tree.nodes, mtl.node_tree.links
	texture, rgb = shader.texture_node(node), nodes.new("ShaderNodeRGB")
	texture.name = "Image Texture"
	links.new(node.inputs["Texture"], texture.outputs["Color"])
	links.new(node.inputs["Reflection Map"], rgb.outputs["Color"])
	shader.correct_image_node_links(mtl)
	assert not node.inputs["Texture"].is_linked and shader.texture_node(node) == texture
	assert node.inputs["Reflection Map"].links[0].from_node == rgb

def test_apply_settings(registered):
	from io_scene_madtracks import shader
	mtl = bpy.data.materials.new("Picked by hand")
	assert not shader.has_settings(mtl)
	with bpy.context.temp_override(material=mtl):
		bpy.ops.material.madtracks_apply_settings()
	assert shader.has_settings(mtl)

class FakeLayout:
	"""Accepts the calls of a panel's draw(). prop() checks that the property exists"""
	def __getattr__(self, name):
		return lambda *args, **kwargs: FakeLayout()
	def prop(self, data, name, **kwargs):
		assert hasattr(data, name), name
	def operator(self, idname, **kwargs):
		category, name = idname.split(".")
		assert hasattr(getattr(bpy.types, f"{category.upper()}_OT_{name}", None), "bl_rna"), idname
		return FakeLayout()

@pytest.mark.parametrize("without_nodes", [False, True])
def test_panel_draws(registered, madtracks_material, without_nodes):
	"""Also when the image nodes were removed by hand"""
	from io_scene_madtracks import shader, gui
	mtl, node = madtracks_material
	if without_nodes:
		mtl.node_tree.nodes.remove(shader.texture_node(node))
		mtl.node_tree.nodes.remove(shader.reflection_map_node(node))
	class Context:
		material = mtl
	assert gui.PanelMadTracksMaterial.poll(Context)
	panel = type("Panel", (), {"layout": FakeLayout(), "draw_image": gui.PanelMadTracksMaterial.draw_image})()
	gui.PanelMadTracksMaterial.draw(panel, Context)
