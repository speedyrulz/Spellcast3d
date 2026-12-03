# Stage 5: Projection and Export

**Projection** bakes the detailed high-poly model's surface onto the picked clean mesh's UVs. The high poly is the
prop's 3D model, or its Omni-Texture while the prop is chosen for one and has a fresh result. The output is a
game-ready low poly with PBR maps, exported as GLB, FBX and OBJ.

## Running the bake

Press **Project textures ↓** on the Retopo page. It bakes every prop that lacks a fresh bake. In the Projection
stage, **Bake textures** (or **Bake again**) bakes the selected prop with its *Bake settings*. A bake made before the
3D model, its Omni-Texture or the clean mesh changed gets an out-of-date chip.

The bake runs on the **processor**, in Spellcast3D's own baker (*spellbake*, inside Instant Meshes' process). A large
bake is split into bands shaded by several worker processes. The same inputs always give byte-identical files.

### How a texel is baked

1. The low poly is cleaned, its UVs optionally repacked, and its tangent frame computed (MikkTSpace).
2. For every sample in a texel, a ray is cast from just outside the low poly back towards it, and the first
   front-facing hit on the high poly is used. A ray that would start inside another part of the low poly starts past
   it, so a finger resting on a thigh doesn't print onto the thigh.
3. At the hit, the high poly's colour, alpha, roughness, metallic, AO, emissive and detail normal are read.
   Ambient occlusion is ray traced where the high poly has no AO map.
4. Samples are averaged. Texels no ray reached are filled outward from their neighbours, so seams and mip levels
   stay clean.

## Settings

| Setting | Default | What it does |
|---|---|---|
| **Texture size** | 4K | width and height of every map: 512, 1K, 2K or 4K |
| **Quality** | Good | samples per texel: **Fast** 1, **Good** 4 (smooth edges), **Best** 9 (slowest) |
| **Ray distance** | Automatic | how far rays search: measured from how far the clean mesh lies from the detailed one, or set by hand as a % of the model's diagonal |
| **Ambient occlusion** | on | bake soft contact shadows into the AO map (skipped when the model brings its own AO map) |
| **Normal map for** | OpenGL | **OpenGL** (Blender, Unity, Godot, glTF) or **DirectX** (Unreal, 3ds Max) |
| **Tangent basis** | MikkTSpace | **MikkTSpace** (Blender, Unreal, Unity HDRP, Substance) or **Per vertex** (three.js, Unity URP, xNormal) |
| **Hard edges** | on, 60° | split normals at edges sharper than the angle |
| **Repack UVs** | on | repack the clean mesh's UV islands before baking |
| **Height map** | off | also bake a 16-bit height map |
| **Also write FBX** / **Also write OBJ** | on | write these formats beside the GLB |

Once a prop's bake is fresh, the save buttons lead and the settings fold away.

## Maps

The bake writes, as available: **Base colour**, **Normal** (and a DirectX copy), **Roughness**, **Metallic**,
**AO**, **ORM** (occlusion / roughness / metallic packed), **Emissive**, **Opacity** and **Height**. The map bar
under the viewer shows each one on the model.

## Painting on the bake

The baked low poly can be touched up right in the viewport with the **marker** and the **clone stamp** (see
[Viewer and Shortcuts](Viewer-and-Shortcuts#painting-tools)). Strokes are saved into the bake's base colour a moment
after each change. Baking again starts from fresh textures, so Spellcast3D asks first if the prop was painted.

## Saving files

The **[.glb] [.fbx] [.obj]** buttons save the selected prop and open your file manager on the result. Spellcast3D never
downloads files through the browser. Everything goes into the `exports` folder:

```
exports/<project name>/<Prop_name>/
    Prop_name.glb                     the bake (Projection)
    Prop_name.fbx                     maps embedded
    Prop_name.obj + .mtl + Prop_name_<map>.png
    Prop_name_high.glb / .fbx / .obj  the 3D model (3D stage buttons)
    Prop_name_retopo.obj              the clean mesh alone (Export all, for a prop that isn't baked)
```

Names come from the prop's name with spaces turned into underscores. Props that share a name get `_2`, `_3` in
project order. A file of the same name is replaced, and nothing else in the folder is touched. Renaming a project
renames its export folder too.

## Export all

**Export all**, the call to action on the Projection page, saves **every prop's best result**:

- the bake, if the prop has one
- else the clean mesh alone (`_retopo.obj`)
- else the 3D model, or its Omni-Texture while that's in use

Your file manager then opens on the project's export folder, so you can drag the files into your game engine.

After Export all, the page goes down to the **Export All** stage (named *rig* in the code, where rigging is planned).
It shows each prop's finished model where it stands in its saved files, with the **Move / Rotate** handles (see
[Retopo → Placing the model](Stage-4-Retopo#placing-the-model)), and says where the exported props are.
