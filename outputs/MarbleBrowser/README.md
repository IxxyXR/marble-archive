# Marble Archive

Double-click **Open Marble.cmd** on this PC. The launcher reuses the server at http://127.0.0.1:8765/ or starts it in the background. The server listens only on this computer. The archive workers are independent.

1. The default view shows downloaded worlds. Choose **All worlds** to include catalogue entries awaiting downloads. Each decorative landscape labelled Placeholder stands in for a missing thumbnail. Thumbnails appear as the downloader records them.
2. Use / for search. The live viewer requests one page at a time and runs filters and optional prompt search on the archive server. Single image and Panorama are separate categories. Saved worlds use browser local storage, tied to this address and browser profile.
3. Click a world to render the full SPZ. Drag to look, scroll to travel, use WASD to move and Q/E to descend or ascend. Shift increases speed. Arrow keys switch worlds. Escape closes the viewer. The reset button returns to the origin. Local links only work on a computer serving the same archive.
4. The server reads recent.db and downloads.sqlite on E:\MarbleArchive in read-only mode. It refreshes its index about every 90 seconds. Reload the page to see changes while scrolling or using prompt search. No online connection is needed for local files. The app expects the archive's UUID directory layout and matching volume letters.
5. For a foreground server use `python browser.py --root E:\MarbleArchive --port 8765` in this folder. Stop a foreground server with Ctrl+C.

## Public likes

Choose **Most liked** in the sort menu or **Filters → Marble likes → Liked only** to show worlds with recorded likes. The heart count on the left is a snapshot from Marble. The heart button on the right saves a world in this browser. Choose **All worlds** to include liked worlds awaiting download. A missing count means the catalogue has no positive count recorded.

## Building a static web copy

1. Prepare a UTF-8 CSV with headers `id,spz,webp` and one public world UUID per row. Give each file's final HTTPS URL or a relative media path. Leave webp empty for placeholders. Leave spz empty to include only the catalogue entry. Use URLs ending in .spz and configure cross-origin access for the web app. Only include work and metadata cleared for publication.
2. Run `python browser.py --export web-copy --manifest links.csv` with a new destination folder. The exporter writes the viewer and selected catalogue records only. It references existing media. It copies no SPZ or thumbnail files, never uploads, and excludes local paths and raw input URLs from metadata. Review titles, creators and prompts before sharing.
3. Test with `python -m http.server 8766 --bind 127.0.0.1 --directory web-copy` and visit http://127.0.0.1:8766/. Serve the folder over HTTP(S) with JavaScript MIME types for .mjs. A browser cannot run it by double-clicking index.html. Actual Archive.org permissions, URLs and cross-origin responses have not been tested.

## Renderer

PlayCanvas 2.24.4 is bundled with its MIT license in site/. The adapted SPZ parser reads v2 three-byte rotations directly in the WebGL2 shader. The view uses a half-turn around X to align Marble coordinates and starts at the origin. No camera metadata is inferred. Tested with v2 files in desktop Chrome. The viewer needs WebGL2 and sufficient GPU memory for one full-resolution scene. SPZ v4 would require a separate Zstandard decoder.


## Creator links

Use http://127.0.0.1:8765/?creator=andybak for an exact creator filter. The gallery and downloader use the archive databases and files on the archive drives.

## World Radio

1. Set any gallery filters first, or start from Saved. **Radio** shuffles all playable results across all pages, skipping metadata-only entries. It takes a snapshot of the selection, so leave and reopen Radio to pick up more downloads. One result stays on screen.
2. **Space** toggles playback. **Left / Right** navigate through the shuffled order. Choose 12, 20, 30 or 60 seconds per world. The default is 12 seconds. Playback holds when the tab is hidden or the information panel is open.
3. Drag to look, use WASD and Q/E to move, or scroll to travel. Automatic movement eases back in after five idle seconds. **M** toggles it. The initial default respects the browser's reduced-motion setting. Travel is estimated from sampled splat positions and may still cross geometry.
4. **F** saves or unsaves the scene. **I** toggles its details. **Explore world** exits playback and opens the normal viewer at its starting viewpoint. Escape returns to the gallery. The full-screen button is optional.
5. The music button plays a local audio file on a loop. Select it again to remove the track. Audio stays on your device and is released on exit. Playback is silent by default.
6. The player preloads one SPZ in CPU memory while PlayCanvas renders the current scene. It fades through black, releases the old scene, then uploads the next one. Slow storage, decoding, GPU uploads or sorting may extend transitions. A failed file is skipped for this session. Five consecutive failures pause playback.

## WebXR

1. Open a world or start World Radio in a browser that supports immersive VR. **Enter VR** appears when the browser reports support on localhost or HTTPS.
2. For a USB-connected Quest with developer mode enabled and debugging authorized, run `adb reverse tcp:8765 tcp:8765` on the PC running the browser server. Open `http://localhost:8765/` in Quest Browser. This keeps the server on loopback. The headset renders the scene itself.
3. Head tracking takes over at the starting viewpoint. Use the left thumbstick to move forward, backward or sideways relative to your gaze. Movement stays level and has no collision detection. Exit VR to reset your position. Radio keeps its timer but suspends automatic camera movement. Use either trigger to pause or resume, the right grip for the next world and the left grip for the previous one. Use the headset's exit control to return to the page.
4. VR requests 80% of the recommended framebuffer dimensions. The full-resolution splats still need to fit in memory. Large worlds may load slowly or exceed a standalone headset's capacity.

## Comparing single-world renderers

1. Open a world and choose **PlayCanvas**, **Spark · Auto LOD** or **Spark · Full** at the top left. Single worlds default to **Spark · Auto LOD**. Use `?renderer=pc` for PlayCanvas or `?renderer=spark` for Spark Full. World Radio uses PlayCanvas.
2. All three modes load the original SPZ. Spark Auto LOD builds a temporary hierarchy in a worker after downloading the entire file. Spark selects the budget for the device. There is no hierarchy stored on disk. Selecting another renderer reloads the scene at its starting pose.
3. On a headset, enter VR, look around for at least 10 seconds, then exit VR to read **Last VR avg**. This estimates application frame rate through the last completed sampling interval. Spark also reports the active splat count at that sample. These readings cannot measure compositor reprojection or GPU time.

The optional Spark bundle is loaded only for Spark views. To reproduce it, install `@sparkjsdev/spark@2.4.0`, `three@0.183.2` and `esbuild@0.28.2` in a scratch npm project. Create `vendor.mjs` with the following exports and run `npx esbuild vendor.mjs --format=esm --bundle --minify --outfile=spark.min.mjs`. Copy the bundle and both upstream licenses to `site/`.

```js
export {SparkRenderer,SplatMesh} from '@sparkjsdev/spark'
export {WebGLRenderer,PerspectiveCamera,Scene,Color,Group} from 'three'
```

## Checking Marble's asset selection

The world details panel shows the archive source and a prediction based on Marble's device and asset rules. A mobile identifier and touch support are both required for its mobile branch. A RAD file takes precedence. Otherwise the preview prefers 150k over 100k. The mobile target prefers 500k, while desktop prefers full resolution. The prediction uses saved metadata and does not contact Marble or change the file loaded.

Add `diagnose=1` to the query string to see the two checks and log the result in the browser console. If the local server was launched with `--diagnostic-log PATH`, this link also reports the five categorical fields and the server records a UTC timestamp. Use a path outside the served site. The log accepts client-reported predictions, including simulated browsers. It cannot verify what a live Marble session fetched.

## Prebuilt Spark LOD

For a local world with an archived SPZ, use Spark 2.4.0's `build-lod --quality --rad` on a working copy of the full file. Put the finished, single-file RAD in `derived/<world-id>.rad` beside the `site` directory. Any such file for a downloaded world will be served to gallery visitors. Keep derivatives out of Git.

After the next index refresh, **Spark · Streamed RAD** appears for that world. Link directly with `?renderer=rad#<world-id>`. Spark requests pages of the prebuilt hierarchy with HTTP byte ranges as the camera moves. The local server supports single-range requests for RAD files. View-dependent detail selection still runs on the device.

## PlayCanvas Streamed SOG

Place the complete output directory at `derived/<world-id>.sog/` beside the `site` directory. It should contain `lod-meta.json` and numbered chunk directories such as `0_0/` with metadata and WebP textures. Only add completed bundles. On the next index refresh, the world gains **PlayCanvas · Streamed SOG** and a direct link using `?renderer=sog#<world-id>`. The server makes these assets available to gallery visitors. World Radio and the static export are unchanged.

Use the home-page cabin buttons to compare **19 regions** with **128 regions**. Both have the same five source levels. The SOG controls persist across scene changes until you refresh the page.

1. **Budget** starts at 500k. Press **A** on the right Quest controller in VR to cycle 500k → 1M → 2M → 500k. A temporary label shows the selected target. PlayCanvas selects whole regions and may render more or fewer splats. Changing budget resets the VR frame-rate average. Wait several seconds before exiting to see the latest result.
2. **Turn** sets the rotation threshold for re-evaluating detail. Compare the engine default of 90° with 15°.
3. **Behind** adjusts the distance penalty for regions behind the viewer. The engine default is 1.5×. Try 3× to prioritise the front more strongly or 1× to disable this weighting. At 1×, rotation alone does not trigger a new selection.

The extra settings are experimental comparisons. Change one at a time. The info panel gives the total bundle size. The browser downloads chunks as needed, so transfer size varies with the viewpoint and browser cache.

The 4.32-million-splat cabin test used splat-transform 3.13.1. In a scratch directory with the original SPZ and an empty `sog` directory, run the following commands. Adjust counts for a different world. Level zero keeps the source count. Lower levels halve the preceding count using adaptive decimation.

```sh
splat-transform cabin.spz level0.ply
splat-transform cabin.spz --decimate-adaptive 2160000 level1.ply
splat-transform level1.ply --decimate-adaptive 1080000 level2.ply
splat-transform level2.ply --decimate-adaptive 540000 level3.ply
splat-transform level3.ply --decimate-adaptive 270000 level4.ply
splat-transform --gpu cpu level0.ply -l 0 level1.ply -l 1 level2.ply -l 2 level3.ply -l 3 level4.ply -l 4 sog/lod-meta.json
```

For the finer version, reuse the same PLY levels and add `--lod-chunk-count 64 --lod-file-count 512` to the final command, with a separate output folder. Place it at `derived/<world-id>.fine.sog/` and use `?renderer=fine#<world-id>`. The cabin's 128 spatial regions are packed into 19 chunk filesets.

## Native 500k comparison

Place Marble's original 500k SPZ in `derived/<world-id>.500k.spz` next to the other comparison files. For a downloaded world, the local gallery offers **Spark · Native 500k SPZ** after indexing. Use `?renderer=500k#<world-id>` or the cabin's **Native 500k SPZ** home-page button. This mode renders the fixed asset in Spark with LOD disabled. The full SPZ remains the archival master.
