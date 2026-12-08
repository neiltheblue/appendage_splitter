# Appendage Splitter (`appendage_splitter.py`)

A Blender 3D Viewport add-on designed to streamline splitting multi-part meshes (such as miniatures, 3D scans, or models with separate appendages/accessories), isolating specific parts as a Boolean cutter, carving overlapping geometry out of the main body, and re-merging the remaining components.

---

## Features

* **0. Scene Setup**
  * **Delete Scene:** One-click scene reset with confirmation prompt that removes all objects and recursively deletes empty collections.
  * **Load STL:** Imports `.stl` files, automatically centers origins (`Origin to Geometry`), frames the model at 75% of the active 3D Viewport, and auto-assigns single-mesh imports to the preparation picker.
  * **Zoom to Selected (75%):** Quickly frames any selected object(s) to fill roughly 75% of the viewport window.
* **1. Prepare Mesh**
  * **Split into Loose Parts:** Separates a selected mesh into individual loose objects, centers each piece's origin to its geometry, moves all separated pieces into a target collection (default: `main`), and frames the scene at 75% with live progress feedback.
* **2. Join Target & Cut**
  * **Automated Target Joining:** Joins selected appendage/target pieces into a single named mesh (default: `Target_Mesh`) and moves it to the top of the Outliner hierarchy (`Scene Collection`).
  * **BVH + Raycast Overlap Detection:** Uses world-space `BVHTree` intersection checks combined with raycasting containment checks to catch both intersecting parts and pieces completely enclosed inside the target mesh.
  * **Batch Difference Boolean Cut:** Converts shared mesh data to single-user automatically, applies a `DIFFERENCE` Boolean modifier (`Exact` or `Fast` solver) to every overlapping object in the collection, deletes zero-vertex leftover meshes, and hides the target mesh once finished.
* **3. Join Collection**
  * **Re-Merge & Clean Up:** Merges all remaining mesh parts in the collection into a single named object (default: `Joined_Collection`), moves it to the top of the Outliner tree, and deletes the now-empty collection.

---

## Requirements

* **Blender:** Version `3.0.0` or newer (tested on Blender 3.x and 4.x).
* No external Python dependencies required (uses built-in `bpy`, `bmesh`, and `mathutils.bvhtree`).

---

## Installation

1. Download `appendage_splitter.py` from this repository.
2. Open Blender and go to **Edit > Preferences > Add-ons**.
3. Click the install button:
   * **Blender 4.2+:** Click the top-right dropdown arrow (`⌄`) and choose **Install from Disk...**
   * **Blender 4.1 and older:** Click **Install...** at the top of the Preferences window.
4. Select `appendage_splitter.py` and click **Install Add-on**.
5. Enable the checkbox next to **Object: Collection Overlap Selector** (or **Appendage Splitter**).
6. Click **Save Preferences** in the bottom-left menu (`≡`) so the add-on auto-loads every time Blender starts.

---

## Usage Workflow

1. Open the 3D Viewport sidebar by pressing **`N`** and select the **Overlap Select** tab.
2. **Load or Prepare Your Model:**
   * Use **Load STL** in **0. Scene Setup** to import a model (or select an existing mesh in your scene).
   * In **1. Prepare Mesh**, pick your object and click **Split into Loose Parts** to separate all disconnected appendages and place them into the `main` collection.
3. **Select Appendages & Cut:**
   * In the 3D Viewport, select the separated parts you want to isolate as your cutter/appendage group.
   * In **2. Join Target & Cut**, set your desired **Target Name** and Boolean **Solver**, then click **Join & Cut Overlapping**.
   * The selected parts are joined at the top of the Outliner, subtracted from any overlapping parts in `main`, and hidden so you can immediately inspect the clean cut.
4. **Finalize the Main Body:**
   * In **3. Join Collection**, enter a **Joined Name** and click **Join Collection** to merge the remaining pieces of `main` into a single clean mesh at the top of the Outliner.

---

## License

This project is open-source and available under the [MIT License](LICENSE).
