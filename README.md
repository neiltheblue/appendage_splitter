# Appendage Splitter (Blender Add-on)

**Appendage Splitter** is a Blender Python (`bpy`) add-on designed for multi-part STL preparation, appendage separation, mesh solidification, Boolean carving, uniform scaling, non-manifold repair, and batch STL export.

It adds two dedicated panels to the 3D Viewport sidebar (`N` key):
1. **Appendage Splitter** — Full multi-part STL splitting, solidification, overlap carving, mesh repair/remeshing, and batch STL export.
2. **Object Utils** — Quick object-level utilities for joining selected items to the scene root, uniform `X/Y/Z` scaling, and Boolean Difference cuts.

---

## Features

### Tab 1: `Appendage Splitter`

#### 0. Scene Setup
* **Delete Scene:** Safely clears all objects and recursively removes empty collections (with a confirmation prompt) and purges unused data blocks.
* **Load STL:** Imports an `.stl` file (compatible with both Blender 4.1+ and Blender 3.x/4.0), centers origins (`Origin to Geometry`) on imported parts, and frames the scene at 75% of the active 3D Viewport.
* **Zoom to Selected (75%):** Frames your current viewport selection so it fills ~75% of the view window.

#### 1. Prepare Mesh
* **Split into Loose Parts:** Separates a selected mesh into individual objects by loose parts, centers each part's origin to its geometry, moves all parts into a target collection (defaulting to `main`), and frames the viewport.
* **Make Parts Solid (Cap Holes):** Enabled by default. Welds microscopic boundary gaps, caps open shell loops, and recalculates outward-facing normals so open shells become closed solid volumes before downstream Boolean cuts.

#### 2. Join Target & Cut
* **Join & Cut Overlapping:** Joins all currently selected target pieces into a single named mesh (default `Target_Mesh`), moves it to the root `Scene Collection`, and detects every mesh in the target collection that intersects or sits completely inside the target volume.
* **Automated Boolean Difference & Cleanup:** Applies a Difference Boolean modifier (`Exact` or `Fast` solver) to each overlapping part, optionally deletes any zero-vertex empty meshes (`Delete Empty Meshes`), and automatically hides the target mesh (`Hide Target After Cut`).

#### 3. Join Collection
* **Join Collection:** Merges all meshes in the active collection into a single named mesh (`Joined_Collection`), moves it to the top of the Outliner tree (`Scene Collection`), and deletes the now-empty collection.

#### 4. Repair & Remesh Item
* **Fix Non-Manifold Edges:** Iteratively removes wire edges and multi-face (`> 2`) non-manifold edges, welds microscopic double vertices, caps simple isolated boundary loops, and recalculates outward normals on a single selected mesh.
* **Voxel Remesh (100% Watertight):** Applies a `VOXEL` Remesh modifier at your chosen **Voxel Size** (with an automatic safety floor to prevent memory exhaustion) to rebuild a mesh into a guaranteed watertight, zero-non-manifold volume.

#### 5. Export Scene STLs
* **Export All Objects as STL:** Selects each mesh object in the scene individually and writes a Binary STL file named `<Object_Name>.stl` directly to your chosen folder using a self-contained pure-Python STL writer.
* **Include Hidden Objects:** Exports hidden meshes (such as target meshes hidden after Step 2) alongside visible meshes while preserving their original viewport visibility states.

---

### Tab 2: `Object Utils`

#### 1. Join Selected to Root
* **Join & Move to Root:** Joins all selected mesh objects into one mesh, assigns a custom name (`Joined_Item`), and links it directly to the root `Scene Collection`.

#### 2. Uniform Scale
* **Apply Uniform Scale:** Scales a chosen mesh object equally along `X`, `Y`, and `Z` by a custom **Scale Factor** (e.g., `1.02` for +2% clearance before a Boolean cut, or `0.5` for 50% size) and optionally bakes the scale directly into the mesh data (`Apply Scale to Mesh Data`).

#### 3. Boolean Difference
* **Cut Main Item:** Subtracts a chosen **Cut Item** from a **Main Item** using a Boolean Difference modifier (`Exact` or `Fast` solver) and optionally hides the Cut Item afterward.

---

## Requirements

* **Blender 3.0 or newer** (tested on Blender 3.x and Blender 4.x).
* No third-party Python dependencies required.

---

## Installation & Auto-Load Setup

1. Download `appendage_splitter.py` to a permanent folder on your computer.
2. Open Blender and navigate to **Edit > Preferences > Add-ons**.
3. Install the script:
   * **Blender 4.2 and newer:** Click the **down-arrow (`⌄`)** in the top-right corner of the Add-ons panel and choose **Install from Disk...**
   * **Blender 4.1 and older:** Click **Install...** at the top of the Preferences window.
4. Select `appendage_splitter.py` and click **Install Add-on**.
5. Enable the checkbox next to **Object: Appendage Splitter**.
6. Click the **menu icon (`≡`)** in the bottom-left corner of Preferences and select **Save Preferences** so the add-on auto-loads every time Blender starts.

---

## Typical Workflow

1. Open the 3D Viewport sidebar by pressing **`N`** and select the **Appendage Splitter** tab.
2. In **0. Scene Setup**, click **Delete Scene** to clear the workspace, then click **Load STL** to import your model.
3. In **1. Prepare Mesh**, keep **Make Parts Solid (Cap Holes)** checked and click **Split into Loose Parts** to separate the model into the `main` collection.
4. Select the appendage parts you want to separate in the viewport, enter a **Target Name** in **2. Join Target & Cut**, and click **Join & Cut Overlapping**.
5. In **3. Join Collection**, click **Join Collection** to merge the remaining body parts into a single root object.
6. *(Optional)* Switch to the **Object Utils** tab to uniformly scale a part for tolerance/clearance or perform additional Boolean Difference cuts, and use **4. Repair & Remesh Item** on any mesh that needs non-manifold cleanup or voxel remeshing.
7. In **5. Export Scene STLs**, click **Export All Objects as STL** and choose an output folder to save each object as its own `.stl` file.
