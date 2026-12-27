# SPDX-License-Identifier: GPL-3.0-or-later
"""Started by run_tests.py inside Blender, as in blender -b --python blender_main.py -- <pytest arguments>"""
import os, sys

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(TESTS, ".pydeps", "py%d%d" % sys.version_info[:2]))
sys.path.insert(0, TESTS)

import pytest

# sys.argv holds Blender's whole command line. run_tests.py puts the pytest arguments after "--",
# which Blender ignores, so everything after it is for pytest
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
# test_tools.py holds the shared fixtures and hooks. It is loaded as a plugin, as it is not named conftest.py
code = pytest.main(["-p", "test_tools", "--rootdir", TESTS, "-c", os.path.join(TESTS, "pytest.ini")] + args)
sys.exit(int(code))
