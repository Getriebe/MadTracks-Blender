# SPDX-License-Identifier: GPL-3.0-or-later
"""Checks that the characteristic subset (data/characteristic_subset.json) still covers every format feature.

With --update-subset (and --full), the subset is recalculated instead.
"""
import pytest

import characteristic
from test_tools import GAMES, game, read_ldo

@pytest.mark.parametrize("game_name", GAMES)
def test_subset_files_exist(game_name):
	"""Every file of the subset must be an unmodified game file, or it would silently not be tested"""
	data = game(game_name)
	if data is None:
		pytest.skip(f"No path configured for the {game_name} game files")
	subset = characteristic.load_subset().get(game_name, {})
	assert subset, f"No characteristic subset for {game_name}; create it with --full --update-subset"
	vanilla = {p.lower() for p in data.vanilla_files(".ldo")}
	missing = [p for p in subset if p.lower() not in vanilla]
	assert not missing, f"Subset files missing or modified: {missing}"

@pytest.mark.slow
@pytest.mark.parametrize("game_name", GAMES)
def test_subset_covers_all_features(game_name, request):
	data = game(game_name)
	if data is None:
		pytest.skip(f"No path configured for the {game_name} game files")
	file_features, sizes = {}, {}
	for path in data.vanilla_files(".ldo"):
		raw, obj = read_ldo(game_name, path)
		file_features[path] = characteristic.features(obj)
		sizes[path] = len(raw)

	if request.config.getoption("--update-subset"):
		characteristic.save_subset(game_name, characteristic.select(file_features, sizes))

	subset = characteristic.load_subset().get(game_name, {})
	all_features = set().union(*file_features.values())
	covered = set().union(*(file_features.get(path, set()) for path in subset)) if subset else set()
	missing = sorted(all_features - covered)
	assert not missing, f"Features not covered by the subset (run with --full --update-subset): {missing}"

	# The stated reasons must still be true for each file
	wrong = {path: sorted(set(reasons) - file_features.get(path, set())) for path, reasons in subset.items()}
	wrong = {path: reasons for path, reasons in wrong.items() if reasons}
	assert not wrong, f"Subset reasons no longer apply: {wrong}"
