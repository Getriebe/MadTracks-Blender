# LDL file format

`.ldl` files contain the lightmap UVs of a level. The names below match the dataclasses in [`ldl.py`](../ldl.py).

The level `<level>.ini` belongs to `Gfx/Lightmaps/<level>.ldl` and the texture `Gfx/Lightmaps/<level>_lgt0000.dds`. Each level has exactly one texture.

There are two versions: **original** and **Steam** release. The layout was checked by reading 46 original and 47 Steam files to their last byte. Statements like "always" and "never" refer to these files.

## Conventions

- All values are **little-endian** and tightly packed, there is no padding.
- **Offset** is relative to the start of the structure. <code>&#8594;</code> means the field directly follows the previous one, because something before it has a variable size.
- &#9888;&#65039; marks **connected values**. They have to agree with other data in this file, or in other files.

| Type | Size | Description |
|---|:-:|---|
| `u32` | 4 | Unsigned integer |
| `f16`, `f32` | 2, 4 | Half and regular float |
| `string` | 2+n | `u8` length n (without the terminator), n ASCII characters, `u8` zero terminator |

## Overview

<pre>
Lightmap
&#9492;&#9472;&#9472; ObjectLightmap      &#215; object_count
    &#9492;&#9472;&#9472; MeshLightmap    &#215; mesh_count
        &#9492;&#9472;&#9472; UV          &#215; uv_count
</pre>

## Lightmap

The whole file.

**Steam**

| Offset | Type | Name | Description |
|:-:|---|---|---|
| 0 | `u32` | `precision` | 16 or 32. &#9888;&#65039; **Type of all UVs in the file**: 16 = `f16`, 32 = `f32` |
| 4 | `u32` | `object_count` | &#9888;&#65039; **Number of `ObjectLightmap` structures that follow** |
| 8 | `ObjectLightmap` &#215; `object_count` | `lightmaps` | |

**Original**

| Offset | Type | Name | Description |
|:-:|---|---|---|
| 0 | `u32` | `object_count` | &#9888;&#65039; **Number of `ObjectLightmap` structures that follow** |
| 4 | `ObjectLightmap` &#215; `object_count` | `lightmaps` | |

The original version has no `precision`, its UVs are always `f32`. There is no version number to tell both apart. A file that starts with 16 or 32 is most likely a Steam file, but it could also be an original file with that many objects.

All Steam files use 16, except for `FRA_Musee_Cops.ldl`, which uses 32. The game refuses others ("Invalid precision type in lightmap file").

## ObjectLightmap

One object placed in the level. A model that is placed several times has several entries with the same name.

| Offset | Type | Name | Description |
|:-:|---|---|---|
| 0 | `u32` | `mesh_count` | &#9888;&#65039; **Number of `MeshLightmap` structures that follow.** &#9888;&#65039; **Also the number of meshes in the first atomic of the `.ldo` file**, other atomics are ignored |
| 4 | `string` | `name` | E.g. `geometry/FRA_Musee_Sol.ldo`, relative to `Gfx/models/`. &#9888;&#65039; **Refers to the `.ldo` file.** In the original version, the extension is `.rws` |
| &#8594; | `MeshLightmap` &#215; `mesh_count` | `mesh_lightmaps` | |

The entries contain no position. If a model was placed several times, only their order can tell which entry belongs to which placement. How that order relates to the level `.ini` isn't known, the files don't list the objects in the same order.

`MadTracks.exe` compares the counts with the loaded level: "lightmap has %d objects, scene has %d" and "Object %s has %d atomics in ldl and %d atomics in scene".

## MeshLightmap

| Offset | Type | Name | Description |
|:-:|---|---|---|
| 0 | `u32` | `uv_count` | &#9888;&#65039; **Number of UVs that follow.** &#9888;&#65039; **Either 0, or the number of vertices of the mesh in the `.ldo` file** |
| 4 | 16 bit: `f16` &#215; 2 &#215; `uv_count`<br>32 bit: `f32` &#215; 2 &#215; `uv_count` | `data` | U and V per vertex, between 0 and 1. V points down. &#9888;&#65039; **Same order as the vertices in the `.ldo` file** |

## Connection to the LDO file

All of this was checked for the Steam files.

&#9888;&#65039; **The meshes are in reverse order.** The first `MeshLightmap` belongs to the last mesh of the atomic, the last one to the first mesh:

| `ObjectLightmap` | `Atomic.meshes` in the `.ldo` |
|---|---|
| `mesh_lightmaps[0]` | `meshes[mesh_count - 1]` |
| `mesh_lightmaps[1]` | `meshes[mesh_count - 2]` |
| ... | ... |
| `mesh_lightmaps[mesh_count - 1]` | `meshes[0]` |

For example, `ANT_Water_Escape.ldo` has meshes with 1330, 248 and 206 vertices. Its lightmap has 206, 248 and 1330 UVs.

&#9888;&#65039; **`uv_count` is 0 in two cases:**

- The mesh doesn't have [mesh flag](ldo.md#mesh) `0x0100`. This includes every mesh with [`Textcoord1uvw`](ldo.md#why-uvw-is-unused).
- The placed object isn't lightmapped at all. Then it is 0 for all of its meshes.

The UVs replace the [placeholder](ldo.md#textcoord1-a-placeholder) in the second texture coordinate of the mesh.
