# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs the test suite inside Blender.

    python tests/run_tests.py                  fast suite, newest Blender found
    python tests/run_tests.py --full           everything, including all game files (slow)
    python tests/run_tests.py --blender 3.4    pick a Blender version (or a path to blender[.exe], or "all")
    python tests/run_tests.py --list           show the Blender versions that were found
    python tests/run_tests.py -- -k ldl -x     everything after "--" goes to pytest

Paths come from tests/config.ini or environment variables:
    MADTRACKS_STEAM, MADTRACKS_ORIGINAL   game data (data.zip or the extracted "data" folder)
    MADTRACKS_BLENDER                     extra Blender executables, separated by os.pathsep
pytest is installed into tests/.pydeps/ on first use, with Blender's own pip.
"""
import argparse, configparser, glob, os, pathlib, platform, re, shutil, subprocess, sys

TESTS = pathlib.Path(__file__).resolve().parent
CONFIG = TESTS / "config.ini"
PYDEPS = TESTS / ".pydeps"
REQUIREMENTS = ["pytest>=7"]

# --- Configuration ---

def read_config():
	config = configparser.ConfigParser()
	if CONFIG.is_file():
		config.read(CONFIG, encoding="utf-8")
	def get(section, key, env):
		value = os.environ.get(env) or config.get(section, key, fallback="")
		return value.strip()
	return {
		"steam": get("game", "steam", "MADTRACKS_STEAM"),
		"original": get("game", "original", "MADTRACKS_ORIGINAL"),
		"blender": [p.strip() for p in re.split(r"[\n" + re.escape(os.pathsep) + "]", get("blender", "paths", "MADTRACKS_BLENDER")) if p.strip()],
	}

# --- Finding Blender ---

def standard_blender_locations():
	"""Default install locations of the official installers, Steam and package managers"""
	home = pathlib.Path.home()
	system = platform.system()
	patterns = []
	if system == "Windows":
		for root in {os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), os.environ.get("ProgramW6432", r"C:\Program Files")}:
			patterns.append(os.path.join(root, "Blender Foundation", "*", "blender.exe"))
			patterns.append(os.path.join(root, "Steam", "steamapps", "common", "Blender", "blender.exe"))
		if os.environ.get("LOCALAPPDATA"): # Per-user installs and the Microsoft Store
			patterns.append(os.path.join(os.environ["LOCALAPPDATA"], "Programs", "Blender Foundation", "*", "blender.exe"))
	elif system == "Darwin":
		for root in ("/Applications", str(home / "Applications")):
			patterns.append(root + "/Blender*.app/Contents/MacOS/Blender")
		patterns.append(str(home / "Library/Application Support/Steam/steamapps/common/Blender/Blender.app/Contents/MacOS/Blender"))
	else:
		patterns += ["/usr/bin/blender", "/usr/local/bin/blender", "/snap/bin/blender", "/opt/blender*/blender",
					 str(home / "blender*/blender"), str(home / ".local/share/Steam/steamapps/common/Blender/blender")]
	found = []
	for pattern in patterns:
		found.extend(glob.glob(pattern))
	on_path = shutil.which("blender")
	if on_path:
		found.append(on_path)
	return found

def blender_version_dir(executable):
	"""Blender keeps its bundled Python in a folder named after its version, e.g. 4.3/"""
	executable = pathlib.Path(os.path.realpath(executable))
	base = executable.parent
	if platform.system() == "Darwin":
		base = base.parent / "Resources"
	dirs = [d for d in base.glob("*.*") if d.is_dir() and re.fullmatch(r"\d+\.\d+", d.name)]
	return max(dirs, key=lambda d: tuple(map(int, d.name.split(".")))) if dirs else None

def blender_version(executable):
	version_dir = blender_version_dir(executable)
	if version_dir is not None:
		return version_dir.name
	try: # Otherwise ask Blender, which takes a few seconds
		output = subprocess.run([executable, "-b", "--factory-startup", "--version"], capture_output=True, text=True, timeout=120).stdout
		match = re.search(r"Blender (\d+\.\d+)", output)
		return match.group(1) if match else None
	except (OSError, subprocess.SubprocessError):
		return None

def find_blenders(config):
	blenders = {} # version -> executable; configured paths win over standard locations
	for executable in standard_blender_locations() + config["blender"]:
		if not os.path.isfile(executable):
			if config["blender"] and executable in config["blender"]:
				print(f"Configured Blender not found: {executable}")
			continue
		version = blender_version(executable)
		if version is not None:
			blenders[version] = os.path.realpath(executable)
	return dict(sorted(blenders.items(), key=lambda item: tuple(map(int, item[0].split(".")))))

def select_blenders(blenders, choice):
	if not blenders:
		sys.exit("No Blender found. Add its path to tests/config.ini ([blender] paths) or MADTRACKS_BLENDER")
	if choice is None:
		version = list(blenders)[-1]
		return {version: blenders[version]}
	if choice == "all":
		return blenders
	if os.path.isfile(choice):
		return {blender_version(choice) or "custom": choice}
	if choice in blenders:
		return {choice: blenders[choice]}
	sys.exit(f"Blender {choice} not found. Found: {', '.join(blenders) or 'none'}")

# --- pytest inside Blender ---

def blender_python(executable):
	version_dir = blender_version_dir(executable)
	if version_dir is None:
		return None
	candidates = sorted((version_dir / "python" / "bin").glob("python*"))
	candidates = [c for c in candidates if c.is_file() and not c.name.endswith(("-config", ".dll"))]
	return str(candidates[0]) if candidates else None

def ensure_pytest(executable):
	python = blender_python(executable)
	if python is None:
		print(f"Cannot find the Python of {executable}; install pytest into it yourself")
		return
	tag = subprocess.run([python, "-c", "import sys; print('py%d%d' % sys.version_info[:2])"], capture_output=True, text=True, check=True).stdout.strip()
	target = PYDEPS / tag
	if (target / "pytest").is_dir():
		return
	print(f"Installing pytest for Blender's Python ({tag}) into {target}")
	subprocess.run([python, "-m", "ensurepip"], capture_output=True) # Only needed if Blender ships without pip
	subprocess.run([python, "-m", "pip", "install", "--disable-pip-version-check", "--target", str(target)] + REQUIREMENTS, check=True)

def run_in_blender(version, executable, config, pytest_args):
	ensure_pytest(executable)
	env = dict(os.environ)
	env["MADTRACKS_STEAM"] = config["steam"]
	env["MADTRACKS_ORIGINAL"] = config["original"]
	env["MADTRACKS_BLENDER_VERSION"] = version
	# Blender stops parsing its own options at "--" and leaves the rest in sys.argv,
	# where blender_main.py picks them up for pytest
	command = [executable, "-b", "--factory-startup", "-noaudio", "--python-exit-code", "1",
			   "--python", str(TESTS / "blender_main.py"), "--"] + pytest_args
	print(f"=== Blender {version}: {executable}", flush=True)
	return subprocess.run(command, env=env, cwd=str(TESTS)).returncode

def main():
	parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	parser.add_argument("--blender", help='Blender version (e.g. 4.3), path to an executable, or "all". Default: newest found')
	parser.add_argument("--list", action="store_true", help="List the Blender versions found and exit")
	parser.add_argument("--full", action="store_true", help="Also run the slow tests over all game files")
	parser.add_argument("--update-baseline", action="store_true", help="Save the current round-trip scores as the new baseline")
	parser.add_argument("--update-subset", action="store_true", help="Recalculate the characteristic subset (needs --full)")
	parser.add_argument("pytest_args", nargs="*", help="Passed on to pytest (put them after --)")
	args = parser.parse_args()

	config = read_config()
	missing = [f"{game} = {config[game]}" for game in ("steam", "original") if config[game] and not os.path.exists(config[game])]
	if missing:
		print("Configured game path does not exist (config.ini or MADTRACKS_* variable):\n  " + "\n  ".join(missing), file=sys.stderr)
		return 2
	blenders = find_blenders(config)
	if args.list:
		for version, executable in blenders.items():
			print(f"{version:6} {executable}")
		return 0

	pytest_args = list(args.pytest_args)
	if args.full:
		pytest_args.append("--full")
	if args.update_baseline:
		pytest_args.append("--update-baseline")
	if args.update_subset:
		pytest_args.append("--update-subset")

	result = 0
	for version, executable in select_blenders(blenders, args.blender).items():
		result |= run_in_blender(version, executable, config, pytest_args)
	return result

if __name__ == "__main__":
	sys.exit(main())
