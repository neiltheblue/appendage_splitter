import re
import bpy

def filter_mesh_objects(self, obj):
    """Filters object picker dropdowns to only show Mesh objects."""
    return obj.type == 'MESH'

def get_or_create_collection(col_name):
    """Gets an existing collection by name or creates and links it to the scene root."""
    clean_name = col_name.strip() or "main"
    col = bpy.data.collections.get(clean_name)
    if col is None:
        col = bpy.data.collections.new(clean_name)
        bpy.context.scene.collection.children.link(col)
    elif clean_name not in bpy.context.scene.collection.children and not any(
        clean_name in c.children for c in bpy.data.collections
    ):
        bpy.context.scene.collection.children.link(col)
    return col

def move_object_to_collection(obj, target_col):
    """Unlinks an object from all current collections and links it exclusively to target_col."""
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    if obj.name not in target_col.objects:
        target_col.objects.link(obj)

def move_object_to_scene_root(obj):
    """Unlinks an object from all collections and links it to the root Scene Collection."""
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    root_col = bpy.context.scene.collection
    if obj.name not in root_col.objects:
        root_col.objects.link(obj)

def remove_empty_collections(col):
    """Recursively removes empty child collections and the collection itself if empty."""
    for child in list(col.children):
        remove_empty_collections(child)
    if len(col.objects) == 0 and len(col.children) == 0:
        bpy.data.collections.remove(col)

def frame_viewport_75(context, use_selected=False):
    """Frames either the entire scene or selected objects so they occupy ~75% of the active 3D Viewport."""
    for area in context.screen.areas:
        if area.type == 'VIEW_3D':
            region = next((r for r in area.regions if r.type == 'WINDOW'), None)
            space = area.spaces.active
            if region and space and space.region_3d:
                with context.temp_override(area=area, region=region):
                    if use_selected:
                        bpy.ops.view3d.view_selected(use_all_regions=False)
                    else:
                        bpy.ops.view3d.view_all(center=False)
                space.region_3d.view_distance *= (1.0 / 0.75)
                break

def update_ui_progress(context, wm, message, step_fraction):
    """Updates both the panel status message and the Blender cursor progress bar."""
    context.scene.appendage_status_msg = message
    wm.progress_update(step_fraction)
    bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=1)

def sanitize_filename(name):
    """Sanitizes an object name into a safe cross-platform filename."""
    cleaned = re.sub(r'[\\/*?:"<>|]+', "_", name).strip()
    return cleaned or "mesh_object"
