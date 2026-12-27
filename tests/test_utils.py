# SPDX-License-Identifier: GPL-3.0-or-later
import io

import mathutils
import pytest

from io_scene_madtracks import utils

@pytest.mark.parametrize("name, expected", [
	("Paint.001", "Paint"),
	("Paint", "Paint"),
	("wood.dds.001", "wood.dds"), # Only the last suffix
	("Paint.1", "Paint.1"), # Not Blender's %03d suffix
	("Paint.0001", "Paint.0001"),
	("Mass = 0.000000", "Mass = 0.000000"),
	("Sign.2", "Sign.2"),
])
def test_remove_dot_suffix(name, expected):
	assert utils.remove_dot_suffix(name) == expected

@pytest.mark.parametrize("kind, values", [
	("u8", (0, 255)), ("u16", (0, 65535)), ("u32", (0, 2**32 - 1)), ("u64", (0, 2**64 - 1)),
	("i8", (-128, 127)), ("i16", (-32768, 32767)), ("i32", (-2**31, 2**31 - 1)), ("i64", (-2**63, 2**63 - 1)),
	("float", (0.5, -2.25)), ("float16", (0.5, -2.25)), ("double", (0.1, -1e300)),
])
def test_number_helpers(kind, values):
	"""Tests if writing single/multiple values reads back exactly the same"""
	f = io.BytesIO()
	getattr(utils, "write_" + kind)(f, values)
	getattr(utils, "write_" + kind)(f, values[0])
	f.seek(0)
	assert getattr(utils, "read_" + kind)(f, len(values)) == values
	assert getattr(utils, "read_" + kind)(f) == values[0]
	assert f.read() == b""

def test_strings():
	"""Tests if writing strings with/without size prepended reads back exactly the same"""
	f = io.BytesIO()
	utils.write_string(f, "geometry/Car.ldo")
	utils.write_string(f, "raw", prepend_size=False)
	f.seek(0)
	assert utils.read_string(f) == "geometry/Car.ldo"
	assert utils.read_string(f, 3) == "raw"

def test_matrix_write_is_inverse_of_read():
	matrix = mathutils.Matrix.LocRotScale((1, 2, 3), mathutils.Euler((0.1, 0.2, 0.3)), (1, 2, -1))
	f = io.BytesIO()
	utils.write_matrix_4x4(f, matrix)
	assert len(f.getvalue()) == 48 # Columns 3, 2, 1, 0 with 3 floats each
	f.seek(0)
	result = utils.read_matrix_4x4(f)
	assert all(abs(a - b) < 1e-6 for row_a, row_b in zip(result, matrix) for a, b in zip(row_a, row_b))
