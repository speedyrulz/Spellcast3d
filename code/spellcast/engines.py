"""Which files a project's models are saved as: "Made for" All formats, Unreal, Unity, Godot or Blender (project.json
"export": {"engine", "collision", "high"}), whether with collision: convex parts the engine uses for physics, and
whether Export all saves the high poly of a baked prop too ("high", on unless switched off).

It is a choice of the saving alone (exports.py), which gets it as one small value, Save. No bake setting is written by
it and no bake goes out of date: another engine takes another save, not another bake. Without an engine (None, "All
formats", what every project starts with) everything is saved exactly as it was before there was a choice. Collision is
kept whatever the engine is, and counts for those of COLLISION alone. Which of a prop's files gets it: exports.py.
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
    # The engine whose collision the model gets (the worker's "collision"), None: none. Only while the format that
    # carries it (COLLISION) is among `formats`.
    collision: str | None = None
    # Export all: the H_ files of a prop whose bake it saves too. A prop without one gets them all the same.
    high: bool = True

    def only(self, fmt: str) -> Save:
        """The same, for a save button, which saves the one format it names whatever the engine is. The loose maps
        come with an FBX alone: an OBJ has its own beside it. Collision comes with the format that carries it alone; but
        for that, a GLB is the same for every engine."""
        collision = self.collision if self.collision and COLLISION[self.collision] == fmt else None
        if fmt == "glb":
            return Save(self.engine, (fmt,), collision=collision)
        return replace(self, formats=(fmt,), maps=self.maps if fmt == "fbx" else (), collision=collision)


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
# The engines a model can be saved with collision for, and the format that carries it: Unreal's is in the FBX, Unity's a
# second FBX beside it, Godot's in the GLB (launchers/spellbake/convert.py COLLISION).
COLLISION = {"unreal": "fbx", "unity": "fbx", "godot": "glb"}
NAMES = {"unreal": "Unreal", "unity": "Unity", "godot": "Godot", "blender": "Blender"}     # in the messages

# project.json "export": what each of its keys may be, the default first.
EXPORT_VALUES: dict[str, tuple[Any, ...]] = {"engine": (None, *ENGINES), "collision": (False, True),
                                            "high": (True, False)}


def export_value(key: Any, value: Any) -> bool:
    """Whether `value` is one of EXPORT_VALUES for `key`. By its type too: 1 == True, but it is no switch."""
    return any(type(value) is type(allowed) and value == allowed for allowed in EXPORT_VALUES.get(key, ()))


def export_settings(value: Any) -> dict[str, Any]:
    """A project's "export" as it is read, repaired: the default for what is missing or none of EXPORT_VALUES."""
    value = value if isinstance(value, dict) else {}
    return {key: value[key] if key in value and export_value(key, value[key]) else allowed[0]
            for key, allowed in EXPORT_VALUES.items()}


def what(export: dict[str, Any]) -> Save:
    """What a project with these settings (export_settings) saves."""
    save = ENGINES.get(export["engine"], Save())
    save = replace(save, high=export.get("high", True))
    return replace(save, collision=save.engine) if export["collision"] and save.engine in COLLISION else save
