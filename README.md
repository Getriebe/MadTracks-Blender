# Mad Tracks Import/Export for Blender

<img src="./img/MTLevel.png" width="400"><img src="./img/MTCar.png" width="400">

A Blender add-on to import and export assets from the game **Mad Tracks**, tested with Blender **3.4** and **4.3**.

| Format | Import | Export | What it is |
|---|:-:|:-:|---|
| `.ldo` | &#10003; | &#10003; | Object/model files (meshes, materials, node hierarchy) — both the original release format and the Steam release format |
| `.ini` (level) | &#10003; | &#10003; | Level layout: placed objects, plus the world mesh, skybox and AI path (not exported) from the matching `.dam` / `.gra` files |
| `.ldl` | &#10003; | &#10005; | Level lightmaps, applied optionally while importing a level |

## Installation

1. Download `io_scene_madtracks-<version>.zip` from the releases page
2. In Blender, open **Edit &#8594; Preferences &#8594; Add-ons**.
   - Blender 4.2 and newer: click the **&#8964;** menu in the top right &#8594; **Install from Disk…**
   - Blender 4.1 and older: click **Install…**
3. Select the zip and enable **Import-Export: Mad Tracks Import/Export**.

The importers and exporters then appear under **File &#8594; Import** and **File &#8594; Export**.

## Usage

### Importing objects (`.ldo`)

**File &#8594; Import &#8594; Mad Tracks object (.ldo)**. You can select several files at once.

- **Texture Path**: the folder that contains the game's textures (`.png` is tried first, then `.dds`).
  If you leave it empty, the add-on looks in `Graph/maps/High/`, relative to the game folder the `.ldo` file is in.

Each file becomes a collection named after the file, with one child collection per *atomic* (`Atomic 0`, `Atomic 1`, …).
Hierarchy nodes without a mesh become empties (for example `DUMMY_OUT`).
Particle emitters of the original release become sphere empties named `Particle <name>`. They are only exported with
**Old version**, like the Steam release, which dropped them.

Data that Blender has no place for is stored as custom properties (*Object Data* and *Material* properties) and written back on export:

| Property | On | Content |
|---|---|---|
| `ldo_flags` | material | Original flags. The export cannot set animated and unknown flags (e.g. `0x0100`, `0x0800`) from the material, so it takes them from here |
| `ldo_animation` | material | Animation name, original release only |
| `ldo_flags` | mesh | Original flags, e.g. whether the mesh can be lightmapped |
| `ldo_is_animated` | atomic collection | Set if the atomic is animated |

### Exporting objects (`.ldo`)

**File &#8594; Export &#8594; Mad Tracks object (.ldo)** exports the **active collection** (click it in the Outliner first).
The collection must be structured like an imported one:

```
MyObject              # active collection, contains no objects directly
├── Atomic 0          # one child collection per atomic, no further sub-collections
│   ├── BODY          # mesh objects (and empties), parented as needed. The object name is the node name
│   ├── DUMMY_OUT
│   └── No Name.001   # unnamed node, like most meshes of the game. Blender's .001 suffix is not exported
└── Atomic 1
    └── ...
```

The game will read any files placed inside `<GameDirectory>/Data/` first before loading them from the data.zip archive. Export files there, e.g. `<GameDirectory>/Data/Gfx/models/Geometry/New_Mirage_Orange.ldo`

Requirements:

- Quads and n-gons are triangulated on export, your mesh in Blender stays as it is.
  To choose the diagonals yourself, triangulate it before (*Face &#8594; Triangulate Faces*).
- Each mesh needs at least one material, at most **4 UV maps** and at most **1 color attribute**.
- Materials use the **MadTracks Shader**, a node group whose inputs are the fields of a Mad Tracks material.
  Imported materials have it, and **New MadTracks Material** in the material specials menu (the &#8964; below the material slots) creates one.
  Edit them in the **MadTracks Material** panel of the material properties. It is the main way to edit them,
  with a checkbox or image picker and a tooltip for each field. It also offers *Apply Material Settings* (backface culling and blend mode)
  when the group was picked in the *Surface* menu by hand.
  The *Surface* panel shows the same inputs, where *Use Color* and *Alpha Blend+Cut* are sliders that count as on above 0.5,
  because Blender 3.4 renders checkbox inputs of a node group as off.
- Materials with a **Principled BSDF** instead, made by hand or imported by older versions of the add-on, are still exported.
  The last column says what of the Principled BSDF is read instead:

  | Input | Exported as | Principled BSDF |
  |---|---|---|
  | *Use Color*, *Color* | `color1` and `FLAG_COLORED1`. Most game materials have a white color | *Base Color* &#8592; a plain color, an **RGB** node, or *Color2* of a **MixRGB** node. Left at Blender's default (0.8 grey), no color is written |
  | *Texture* | The image of the **Image Texture** connected here is the `texture` (`FLAG_TEXTURED`). Without an image there is none | *Base Color* &#8592; an **Image Texture**, or *Color1* of a **MixRGB** node |
  | *Alpha* | Alpha of `color1`. Below 1 also writes `FLAG_TRANSPARENT`, as if *Alpha Blend+Cut* were on | *Alpha* below 1, or the constant of a **Math** node (*Multiply*) with the Image Texture's alpha. Below 1 also writes `FLAG_TRANSPARENT` |
  | *Alpha Blend+Cut* | `FLAG_TRANSPARENT`. On blends with *Alpha* × texture alpha and cuts out alpha 0. Off is opaque, like in the game, which ignores the texture alpha then. *Alpha* below 1 also sets the flag | *Alpha* &#8592; the Image Texture's alpha, directly or through that Math node. An *Alpha Clip* node (*Greater Than*) keeps it opaque |
  | *Emission Strength* | `emissive_strength` (`FLAG_EMISSIVE`), if above 0. The texture glows with it, without the color, like in the game | Brightest channel of *Emission Color* × *Emission Strength*, if above 0.01 |
  | *Highlight Exponent* | `specularity`, the sun's highlight (`FLAG_SPECULAR`), if above 0. The game files use 10. Computed like the game's Phong highlight | None. 10 whenever there is a reflection map |
  | *Reflection Map* | The image of the **Environment Texture** connected here is the reflection map (`envmap`, `FLAG_ENVMAP`). Without an image there is none. Blender shows it as a mirror ball, the game looks it up as a cube map, so [reflections look different](docs/ldo.md#reflection-and-highlight) | *Roughness* &#8592; an **Image Texture** |
  | *Reflection Strength* | `envmapcoeff`, how strongly the reflection map is added | *Specular* (*Specular IOR Level* in Blender 4) |
  | *Lightmap* | Not exported. Importing a level with lightmaps connects them here | Not exported. Importing a level multiplies them into *Base Color* |
- Texture names are written without their extension (`wood.png` &#8594; `wood`).
- Enable **Old version** to write the format used before the Steam release.

### Importing levels (`.ini`)

**File &#8594; Import &#8594; Mad Tracks level (.ini)**. Select a level `.ini` from inside the game's folder structure.
The importer finds the related files relative to the `.ini` file:

| File | Looked up at |
|---|---|
| Level settings / AI path | same folder: `<level>.dam`, `<level>.gra` |
| World definition | `../universes/<World>.ini` |
| Object descriptors | `../Descriptors/` |
| Models | `../../Gfx/models/Geometry/` |
| Textures (default) | `../../Graph/maps/High/` |
| Lightmaps | `../../Gfx/Lightmaps/<level>.ldl` + `<level>_lgt0000.dds` |

The imported `<level>` collection contains:

- `<level>_instances`: one collection-instance empty per placed object
- `<level>_library`: the imported source objects (hidden), which the instances point to
- the world mesh (`<world mesh>_instance`), the `Skybox` and `<level>_Path` (the AI path). They come from other files of the level and are not exported

Enable **Import lightmap** to load the `.ldl` file and multiply it onto the materials, using a second UV map named `lightmap`.

### Exporting levels (`.ini`)

Select the level collection (the one that contains `<level>_instances`) and use **File &#8594; Export &#8594; Mad Tracks level (.ini)**.
Every collection-instance empty in `<level>_instances` is written out with its position and orientation.
Imported track pieces that the game attaches to the end of the previous piece (its `DUMMY_OUT`) have no position in the `.ini`.
They are written without one again, unless you moved them or changed the piece before them.

## Troubleshooting

Error messages appear in Blender's status bar. For more detail, set `DEBUG = True` in `ldo.py`, then open
**Window &#8594; Toggle System Console** (Windows), or start Blender from a terminal.

## Development

### Live editing (Windows)

Link the source folder into Blender's add-on folder instead of copying it (a directory junction doesn't need admin rights):

```powershell
New-Item -ItemType Junction -Path "$env:APPDATA\Blender Foundation\Blender\<version>\scripts\addons\io_scene_madtracks" -Target "<path to this folder>"
```

After you edit a file, press **F3 &#8594; Reload Scripts** in Blender. `__init__.py` reloads every submodule,
so the new code is used straight away without restarting Blender.

### Building a release

```powershell
python build.py
```

This syntax-checks all modules and writes `dist/io_scene_madtracks-<version>.zip`. The version comes from `bl_info` in `__init__.py`.

### Tests

The tests run inside Blender with pytest. They need the game files, which are not part of this repository:

1. Copy `tests/config.example.ini` to `tests/config.ini` and enter the paths to the game data (the Steam `data.zip`
   and/or the original release's `Data/data` folder). Environment variables `MADTRACKS_STEAM`, `MADTRACKS_ORIGINAL`
   and `MADTRACKS_BLENDER` override the file.
2. Run:

```powershell
python tests/run_tests.py
```

| Option | Effect |
|---|---|
| *(none)* | Fast suite (a few seconds): unit tests, export edge cases, and a characteristic subset of the game files |
| `--full` | Also all unmodified game files and all levels (a few minutes) |
| `--blender 3.4` | Blender version, path to an executable, or `all`. Default: the newest one found. `--list` shows them |
| `--update-baseline` | Saves the current round-trip and level scores as the reference for this Blender version |
| `--update-subset` | Recalculates the characteristic subset (with `--full`) |
| `-- <args>` | Passed on to pytest, e.g. `-- -k roundtrip -x` |

Blender is found in its standard install locations and on `PATH`. pytest is installed on first use into `tests/.pydeps/`.
Only unmodified game files are tested; they are recognised by the hashes in `tests/data/vanilla_hashes.json`.
Reports with scores and differences per file are written to `tests/reports/` as Markdown. Files that match 100% are left out.
Fast runs and runs filtered with `-k` write to `..._partial.md`, so the reports of the last full run stay.
Differences the comparison ignores on purpose are listed in [tests/Tests.md](tests/Tests.md).

### Code layout

| File | Purpose |
|---|---|
| `__init__.py` | Add-on metadata, registration, reloading |
| `gui.py` | Import/export operators, *New MadTracks Material*, the *MadTracks Material* panel, and menu entries |
| `ldo.py`, `ldl.py` | Data classes that describe the file formats, and reading/writing them (no Blender scene access) |
| `import_ldo.py`, `export_ldo.py` | Conversion between the `.ldo` data classes and the Blender scene |
| `import_level.py`, `export_level.py` | Level `.ini` reader/writer |
| `shader.py` | The MadTracks Shader node group, and the nodes around it in a material |
| `import_ldl.py` | Applies lightmaps to an imported level (UV map and material setup) |
| `utils.py` | Binary read/write helpers |
| `compat.py` | Workarounds for API differences between Blender versions |

## License

This add-on is released under the [GNU General Public License v3.0 or later](LICENSE) (SPDX: `GPL-3.0-or-later`).

Mad Tracks and its assets belong to their respective owners. This project is not affiliated with them,
and it does not include any game files.
