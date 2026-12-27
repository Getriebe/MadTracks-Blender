# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared helpers for the tests, covering game files, Blender scene handling, reports and baselines.

Loaded as a pytest plugin by blender_main.py ("-p test_tools").
"""
import hashlib, importlib.util, io, json, os, pathlib, sys, time, zipfile

import bpy
import pytest

TESTS = pathlib.Path(__file__).resolve().parent
REPO = TESTS.parent
DATA = TESTS / "data"
REPORTS = TESTS / "reports"
CACHE = TESTS / ".cache"
BLENDER_VERSION = "%d.%d" % bpy.app.version[:2]
BASELINES = TESTS / "baselines" / BLENDER_VERSION
GAMES = ("steam", "original")

# --- The add-on ---

def load_addon():
	"""Imports the repository as the package io_scene_madtracks, whatever its folder is called"""
	if "io_scene_madtracks" in sys.modules and pathlib.Path(sys.modules["io_scene_madtracks"].__file__).parent == REPO:
		return sys.modules["io_scene_madtracks"]
	for name in [m for m in sys.modules if m == "io_scene_madtracks" or m.startswith("io_scene_madtracks.")]:
		del sys.modules[name]
	spec = importlib.util.spec_from_file_location("io_scene_madtracks", REPO / "__init__.py", submodule_search_locations=[str(REPO)])
	module = importlib.util.module_from_spec(spec)
	sys.modules["io_scene_madtracks"] = module
	spec.loader.exec_module(module)
	return module

addon = load_addon()
from io_scene_madtracks import ldo, ldl, import_ldo, export_ldo, import_ldl, import_level, export_level, utils

# --- Game files ---

class GameData:
	"""Game files from a zip (e.g. data.zip) or a folder. Paths are relative to the data root, e.g. Gfx/models/Geometry/X.ldo"""
	def __init__(self, name, source):
		self.name = name
		self.source = pathlib.Path(source)
		self.is_zip = self.source.is_file()
		self._zip = zipfile.ZipFile(self.source) if self.is_zip else None
		if self.is_zip:
			names = [n for n in self._zip.namelist() if not n.endswith("/")]
		else:
			names = [p.relative_to(self.source).as_posix() for p in self.source.rglob("*") if p.is_file()]
		self.paths = {n.lower(): n for n in names} # Case-insensitive lookup
		self._vanilla = {}

	def read(self, path):
		path = self.paths[path.lower()]
		if self.is_zip:
			return self._zip.read(path)
		return (self.source / path).read_bytes()

	def vanilla_files(self, extension):
		"""Unmodified game files with this extension, checked against data/vanilla_hashes.json"""
		if extension not in self._vanilla:
			hashes = vanilla_hashes()[self.name]
			files = []
			for key, expected in hashes.items():
				if key.endswith(extension) and key in self.paths and hashlib.sha256(self.read(key)).hexdigest() == expected:
					files.append(self.paths[key])
			self._vanilla[extension] = sorted(files, key=str.lower)
		return self._vanilla[extension]

	def folder(self):
		"""A folder with the game files, for code that opens files itself (levels). Zips are extracted once, without textures"""
		if not self.is_zip:
			return self.source
		stat = self.source.stat()
		target = CACHE / f"{self.name}-{stat.st_size}-{int(stat.st_mtime)}"
		done = target / ".extracted"
		if not done.is_file():
			for name in self._zip.namelist():
				if name.lower().startswith("graph/") or name.endswith("/"):
					continue # Textures are replaced by stubs in the tests
				self._zip.extract(name, target)
			done.write_text("ok")
		return target

	def path(self, relative):
		"""Real path of a file inside folder()"""
		return self.folder() / self.paths[relative.lower()]

_vanilla_hashes = None
def vanilla_hashes():
	global _vanilla_hashes
	if _vanilla_hashes is None:
		_vanilla_hashes = json.loads((DATA / "vanilla_hashes.json").read_text())
	return _vanilla_hashes

_games = {}
def game(name):
	"""GameData for "steam" or "original", or None if its path is not configured. A configured path that does not exist is an error"""
	if name not in _games:
		source = os.environ.get("MADTRACKS_" + name.upper(), "").strip()
		if source and not os.path.exists(source):
			raise pytest.UsageError(f"The {name} game path does not exist: {source}")
		_games[name] = GameData(name, source) if source else None
	return _games[name]

def file_params(extension, games=GAMES, only=None):
	"""pytest parameters (game name, path) for all vanilla files, or for the files in only[game]"""
	params = []
	for name in games:
		data = game(name)
		if data is None:
			params.append(pytest.param(name, None, id=f"{name}-not-configured", marks=pytest.mark.skip(reason=f"No path configured for the {name} game files")))
			continue
		files = data.vanilla_files(extension)
		if not files:
			raise pytest.UsageError(f"The {name} game path contains no unmodified {extension} files: {data.source}\n"
									"It must be the data root, the folder (or zip) that contains Bin and Gfx")
		if only is not None:
			wanted = {p.lower() for p in only.get(name, {})}
			files = [f for f in files if f.lower() in wanted]
		params.extend(pytest.param(name, f, id=f"{name}/{f}") for f in files)
	return params

def read_ldo(game_name, path):
	data = game(game_name).read(path)
	return data, ldo.read(io.BytesIO(data), os.path.splitext(os.path.basename(path))[0])

# --- Blender scene ---

def clear_scene():
	ids = []
	for collection in (bpy.data.objects, bpy.data.collections, bpy.data.meshes, bpy.data.materials, bpy.data.images):
		ids.extend(collection)
	if ids:
		bpy.data.batch_remove(ids)

def stub_texture(texture_path, name):
	"""Replaces texture loading with an empty image that remembers the file name, like a loaded one"""
	filepath = os.path.join(str(texture_path), name + ".png")
	for image in bpy.data.images:
		if image.filepath == filepath:
			return image
	image = bpy.data.images.new(name, 1, 1)
	image.filepath = filepath
	return image

@pytest.fixture(autouse=True)
def blender_scene(monkeypatch):
	"""Every test starts with an empty scene, and textures are not loaded from disk"""
	clear_scene()
	monkeypatch.setattr(import_ldo, "load_texture", stub_texture)
	monkeypatch.setattr(import_ldl, "load_texture", stub_texture)
	yield
	clear_scene()

# --- Reports and baselines ---

class Table:
	"""Rows of one report, written to reports/<name>_<Blender version>.md at the end of the run.
	A fast run or one filtered with -k writes to ..._partial.md, so it doesn't replace the report of a full run.
	Rows added with perfect=True (100% match) only go into the baseline, not into the report"""
	def __init__(self, name, columns, description=""):
		self.name = name
		self.columns = columns
		self.description = description
		self.rows = {}
		self.perfect = set()

	def add(self, key, perfect=False, **row):
		self.rows[key] = row
		if perfect:
			self.perfect.add(key)

	def baseline(self):
		path = BASELINES / f"{self.name}.json"
		return json.loads(path.read_text()) if path.is_file() else None

	def write(self, update_baseline, partial):
		if not self.rows:
			return
		REPORTS.mkdir(exist_ok=True)
		rows = dict(sorted(self.rows.items(), key=lambda item: item[0].lower()))
		listed = {key: row for key, row in rows.items() if key not in self.perfect}
		lines = [f"# {self.name} (Blender {BLENDER_VERSION}, {time.strftime('%Y-%m-%d %H:%M')})", ""]
		if self.description:
			lines += [self.description, ""]
		lines += [f"100% match if not listed ({len(rows) - len(listed)} of {len(rows)}).", ""]
		if listed:
			lines += ["| File | " + " | ".join(self.columns) + " |", "|---" * (len(self.columns) + 1) + "|"]
		for key, row in listed.items():
			cells = [format_cell(row.get(column)) for column in self.columns]
			lines.append(f"| {key} | " + " | ".join(cells) + " |")
		suffix = "_partial" if partial else ""
		(REPORTS / f"{self.name}_{BLENDER_VERSION}{suffix}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
		if update_baseline:
			BASELINES.mkdir(parents=True, exist_ok=True)
			baseline = self.baseline() or {}
			for key, row in rows.items():
				baseline[key] = {k: v for k, v in row.items() if k in ("status", "scores", "value")}
			(BASELINES / f"{self.name}.json").write_text(json.dumps(dict(sorted(baseline.items())), indent=1))

def format_cell(value):
	if value is None:
		return ""
	if isinstance(value, float):
		return f"{value * 100:.1f}%"
	if isinstance(value, (list, tuple)):
		return "<br>".join(str(v).replace("|", "\\|") for v in value)
	return str(value).replace("|", "\\|")

_tables = {}
def table(name, columns, description=""):
	if name not in _tables:
		_tables[name] = Table(name, columns, description)
	return _tables[name]

# --- pytest hooks ---

def pytest_addoption(parser):
	parser.addoption("--full", action="store_true", help="Run the slow tests over all game files")
	parser.addoption("--update-baseline", action="store_true", help="Save the scores of this run as the baseline")
	parser.addoption("--update-subset", action="store_true", help="Recalculate data/characteristic_subset.json")

def pytest_collection_modifyitems(config, items):
	if config.getoption("--full"):
		return
	skip = pytest.mark.skip(reason="slow: run with --full")
	for item in items:
		if "slow" in item.keywords:
			item.add_marker(skip)

def pytest_sessionfinish(session):
	partial = not session.config.getoption("--full") or bool(session.config.getoption("keyword"))
	for t in _tables.values():
		t.write(session.config.getoption("--update-baseline"), partial)

def pytest_report_header(config):
	lines = [f"Blender {bpy.app.version_string}, add-on from {REPO}"]
	for name in GAMES:
		data = game(name)
		lines.append(f"{name}: {data.source if data else 'not configured'}")
	return lines
