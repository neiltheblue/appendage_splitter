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
