# Appendage Splitter

A Blender 3D Viewport sidebar add-on designed to streamline splitting multi-part STL meshes, capping open shells into solid volumes, isolating appendages or sub-assemblies, carving overlapping geometry with Difference Boolean operations, repairing non-manifold edges, and batch-exporting watertight STL files.

## Features

The add-on adds two tabs to the 3D Viewport sidebar (`View3D > Sidebar (N)`): **Appendage Splitter** and **Boolean cutter**.

---

### Tab 1: Appendage Splitter (`View3D > Sidebar (N) > Appendage Splitter`)

Organizes the full STL splitting, carving, and export pipeline into five sequential stages:

#### 0. Scene Setup
* **Delete Scene:** Removes all objects, empty collections, and orphaned data blocks from the current scene (with a confirmation dialog).
* **Load STL:** Imports an `.stl` file (compatible with both Blender 4.1+ and Blender 3.x–4.0), automatically centers origins (`Origin to Geometry`) on imported meshes, assigns single-mesh imports to Step 1, and frames the viewport at **75%**.
* **Zoom to Selected (75%):** Frames your currently selected objects so they occupy roughly 75% of the active 3D Viewport.

#### 1. Prepare Mesh
* **Make Parts Solid (Cap Holes):** Welds microscopic boundary gaps, caps open boundary loops, and recalculates outward-facing normals on each separated piece so hollow shells become closed solid volumes before downstream Boolean operations.
* **Split into Loose Parts:** Separates a selected mesh object into individual objects by loose parts (`Separate > By Loose Parts`), applies shell capping when enabled, centers each piece's origin (`Origin to Geometry`), moves all parts into a target collection (defaulting to `main`), and frames the scene at **75%** with live progress indicators.

#### 2. Join Target & Cut
* **Join & Cut Overlapping:** Combines target preparation and Boolean carving into a single automated step:
  1. Joins all currently selected mesh pieces into a single target mesh (`Target_Mesh`) and moves it to the root `Scene Collection` at the top of the Outliner tree.
  2. Detects every mesh object in the chosen collection (including nested sub-collections and parts completely enclosed inside the target via raycasting) that overlaps with the target mesh.
  3. Applies a **Difference** Boolean modifier (`Exact` or `Fast` solver) to every overlapping object, making shared mesh data single-user first when necessary.
  4. Automatically deletes empty zero-vertex meshes and hides the target mesh once cutting completes.

#### 3. Join Collection
* **Join Collection:** Merges all remaining mesh pieces in the chosen collection into a single named object (`Joined_Collection`), moves it to the root `Scene Collection` at the top of the Outliner tree, and removes the now-empty collection.

#### 4. Export Scene STLs
* **Export All Objects as STL:** Batch-exports every mesh object in the scene as an individual Binary STL file named `<Object_Name>.stl` using a self-contained pure-Python Binary STL writer.
* **Include Hidden Objects:** Exports hidden meshes (such as target meshes hidden after Step 2) alongside visible meshes and restores their original visibility states afterward.
* **Fix Non-Manifold Edges:** Runs an iterative `bmesh` cleanup pass (welding duplicate vertices, dissolving degenerate faces/edges, stripping wire and multi-face non-manifold edges, capping simple boundary loops, and recalculating outward normals) and writes the repaired geometry back to the scene mesh.
* **Voxel Remesh (100% Watertight):** Applies a `REMESH` modifier in `VOXEL` mode at your chosen **Voxel Size** (default `0.1000`, with a built-in safety floor relative to object dimensions) to rebuild each mesh into a 100% watertight, zero-non-manifold volume before exporting. Reports the exact before-and-after non-manifold edge count in Blender's status bar.

---

### Tab 2: Boolean cutter (`View3D > Sidebar (N) > Boolean cutter`)

Provides a standalone two-step utility for quick manual Boolean subtraction between any two meshes:

#### 1. Join Selected to Root
* **Join & Move to Root:** Joins all currently selected mesh objects into a single mesh, unlinks it from any collection so it sits directly at the root `Scene Collection` at the top of the Outliner tree, and renames both the object and mesh datablock to your chosen **Name** (defaulting to `Joined_Item`).

#### 2. Boolean Difference
* **Cut Main Item:** Selects your **Main Item** and **Cut Item** via mesh-filtered pickers (with eyedroppers), applies a **Difference** Boolean modifier (`Exact` or `Fast` solver) to subtract the **Cut Item** from the **Main Item**, and optionally hides the **Cut Item** afterward (`Hide Cut Item After Cut`).

---

## Requirements

* **Blender 3.0 or newer** (tested on Blender 3.x and Blender 4.x)
* No external Python dependencies required

---

## Installation & Auto-Load Setup

1. Download `appendage_splitter.py` (or `appendage_splitter-v5.py`) to your computer.
2. Open Blender and navigate to **Edit > Preferences > Add-ons**.
3. Install the script:
   * **Blender 4.2 and newer:** Click the **down-arrow icon (`⌄`)** in the top-right corner of the Add-ons panel and select **Install from Disk...**
   * **Blender 4.1 and older:** Click the **Install...** button at the top of the Preferences window.
4. Select the `.py` file and click **Install Add-on**.
5. Enable the checkbox next to **Object: Appendage Splitter**.
6. Click the **menu icon (`≡`)** in the bottom-left corner of Preferences and select **Save Preferences** so the add-on loads automatically every time Blender starts.

---

## Typical Workflow

1. Open the 3D Viewport sidebar by pressing **`N`** and select the **Appendage Splitter** tab.
2. In **0. Scene Setup**, click **Delete Scene** to clear default objects, then click **Load STL** to import your model.
3. In **1. Prepare Mesh**, ensure **Make Parts Solid (Cap Holes)** is checked and click **Split into Loose Parts** to separate all disconnected pieces into the `main` collection as solid volumes.
4. In the 3D Viewport, select the specific pieces you want to isolate as your appendage/target (use **Zoom to Selected (75%)** as needed).
5. In **2. Join Target & Cut**, set your **Target Name** and click **Join & Cut Overlapping**. The target pieces are joined at the top of the Outliner, subtracted from overlapping parts in `main`, and automatically hidden.
6. In **3. Join Collection**, enter a **Joined Name** and click **Join Collection** to merge the remaining body pieces into a single object at the top of the Outliner.
7. *(Optional)* Switch to the **Boolean cutter** tab if you need to join additional parts to the scene root or subtract a specific **Cut Item** from a **Main Item**.
8. In **4. Export Scene STLs**, enable **Voxel Remesh (100% Watertight)** (and adjust **Voxel Size** if needed) or **Fix Non-Manifold Edges**, then click **Export All Objects as STL** to save each object to your chosen folder.

---

## Notes on Overwriting & Mesh Repair

* **File Overwriting:** Exporting into a folder that already contains `.stl` files matching your Blender object names will overwrite those existing files. Duplicate object names within the same export batch are automatically suffixed (`_1`, `_2`, etc.).
* **Choosing Between Repair Modes:**
  * Use **Fix Non-Manifold Edges** when you want to preserve exact original triangle topology while cleaning up minor Boolean artifacts.
  * Use **Voxel Remesh (100% Watertight)** when preparing complex Boolean-cut meshes for 3D printing slicers where zero non-manifold edges are required. Smaller voxel sizes preserve finer surface details at the cost of higher polygon counts and longer processing time.

## License

This project is licensed under the GNU General Public License v3.0 (GPL-3.0), matching Blender's add-on licensing standard.
