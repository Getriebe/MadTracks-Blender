# SPDX-License-Identifier: GPL-3.0-or-later
"""ldl.py without game files. The game files are checked in test_format_rules.py and test_level.py"""
import io

import pytest

from test_tools import ldl

def make_lightmap(precision, object_count, uv_count=3):
	uvs = [(0.25, 0.5)] * uv_count # Exact in f16 and f32
	objects = [ldl.ObjectLightmap(f"geometry/Object_{i}.ldo", [ldl.MeshLightmap(list(uvs)), ldl.MeshLightmap([])]) for i in range(object_count)]
	return ldl.Lightmap(precision, objects)

@pytest.mark.parametrize("precision", [16, 32, None])
def test_roundtrip(precision):
	lightmap = make_lightmap(precision, 2)
	out = io.BytesIO()
	ldl.write(out, lightmap)
	assert ldl.read(io.BytesIO(out.getvalue())) == lightmap

@pytest.mark.parametrize("object_count", [16, 32])
def test_old_version_with_16_or_32_objects(object_count):
	"""The object count of an old version file looks like a precision, the reader must still detect the old version"""
	lightmap = make_lightmap(None, object_count)
	out = io.BytesIO()
	ldl.write(out, lightmap)
	assert ldl.read(io.BytesIO(out.getvalue())) == lightmap

def test_trailing_data_is_an_error():
	out = io.BytesIO()
	ldl.write(out, make_lightmap(16, 1))
	with pytest.raises(Exception):
		ldl.read(io.BytesIO(out.getvalue() + b"\x00" * 4))
