"""Which files a project's models are saved as: "Made for" All formats, Unreal, Unity, Godot or Blender (project.json
"export": {"engine"}).

It is a choice of the saving alone (exports.py), which gets it as one small value, Save. No bake setting is written by
it and no bake goes out of date: another engine takes another save, not another bake. Without an engine (None, "All
formats", what every project starts with) everything is saved exactly as it was before there was a choice.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

FORMATS = ("glb", "fbx", "obj")


@dataclass(frozen=True)
class Save:
    """What is saved of a model, whichever it is: the high poly, a bake, each of its LODs."""

    engine: str | None = None               # who it is for, for the messages; None: nobody in particular
    formats: tuple[str, ...] = FORMATS
    # The direction of the FBX's and OBJ's normal map ("opengl", "directx"); None: the bake's own, and OpenGL for a
    # high poly. (A GLB's is always OpenGL: glTF says so.)
    normal: str | None = None
    maps: tuple[str, ...] = ()              # the maps written beside the FBX as PNGs too, of those the model has

    def only(self, fmt: str) -> Save:
        """The same, for a save button, which saves the one format it names whatever the engine is. The loose maps
        come with an FBX alone: an OBJ has its own beside it. A GLB is the same for every engine."""
        if fmt == "glb":
            return Save(self.engine, (fmt,))
        return replace(self, formats=(fmt,), maps=self.maps if fmt == "fbx" else ())


# An FBX has no slot for AO, a packed ORM map or a height, so the engines that read FBX get their maps loose as well.
# Unreal reads the packed one (ORM), Unity's materials take the three apart.
ENGINES: dict[str, Save] = {
    "unreal": Save("unreal", ("fbx",), "directx",
                   ("basecolor", "normal_directx", "orm", "emissive", "opacity", "height")),
    "unity": Save("unity", ("fbx",), "opengl",
                  ("basecolor", "normal", "metallic", "roughness", "ao", "emissive", "opacity", "height")),
    "godot": Save("godot", ("glb",)),
    "blender": Save("blender", ("glb",)),
}
NAMES = {"unreal": "Unreal", "unity": "Unity", "godot": "Godot", "blender": "Blender"}     # in the messages

# project.json "export": what each of its keys may be, the default first.
EXPORT_VALUES: dict[str, tuple[Any, ...]] = {"engine": (None, *ENGINES)}


def export_settings(value: Any) -> dict[str, Any]:
    """A project's "export" as it is read, repaired: the default for what is missing or none of EXPORT_VALUES."""
    value = value if isinstance(value, dict) else {}
    return {key: value[key] if key in value and value[key] in allowed else allowed[0]
            for key, allowed in EXPORT_VALUES.items()}


def what(export: dict[str, Any]) -> Save:
    """What a project with these settings (export_settings) saves."""
    return ENGINES.get(export["engine"], Save())
