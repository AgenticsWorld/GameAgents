"""blender -b --python blender_to_glb.py -- <输入> <输出.glb> <减面比例 0-1>"""
import sys
from pathlib import Path

import bpy

src, dst, ratio = sys.argv[sys.argv.index("--") + 1:][:3]
ext = Path(src).suffix.lower()
if ext == ".blend":
    bpy.ops.wm.open_mainfile(filepath=src)
else:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=src)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=src)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=src)
    elif ext == ".stl":
        bpy.ops.wm.stl_import(filepath=src)
    elif ext == ".ply":
        bpy.ops.wm.ply_import(filepath=src)
    else:
        bpy.ops.wm.usd_import(filepath=src)
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
if not meshes:
    raise SystemExit("no mesh in " + src)
before = sum(len(o.data.polygons) for o in meshes)
if float(ratio) < 1:
    for o in meshes:
        if len(o.data.polygons) > 50:
            m = o.modifiers.new("GameAgentsDecimate", "DECIMATE")
            m.ratio = float(ratio)
bpy.ops.export_scene.gltf(filepath=dst, export_format="GLB", export_apply=True, export_yup=True)
print(f"GAMEAGENTS_OK faces={before} ratio={ratio} out={dst}")
