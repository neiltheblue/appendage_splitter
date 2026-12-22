bl_info = {
    "name": "Appendage Splitter",
    "author": "neiltheblue",
    "version": (2, 3, 4),
    "blender": (4, 0, 0),
    "location": "View3D > Sidebar (N) > Appendage Splitter / Splitter Tools",
    "description": "Splits STL meshes, caps open shells into solid parts, carves overlapping appendages via Boolean cuts, and exports STLs",
    "category": "Object",
}

if "bpy" in locals():
    import importlib

    importlib.reload(utils)
    importlib.reload(geometry)
    importlib.reload(properties)
    importlib.reload(operators)
    importlib.reload(ui)
else:
    import bpy
    from . import geometry, operators, properties, ui, utils


def register():
    properties.register()
    operators.register()
    ui.register()


def unregister():
    ui.unregister()
    operators.unregister()
    properties.unregister()


if __name__ == "__main__":
    register()
