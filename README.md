# Marble Archive

A local browser and preservation toolkit for Marble Gaussian splat worlds. World Radio plays a shuffled sequence of worlds from the current search or saved collection.

## Browse an existing archive

1. Install Python 3.10 or newer. The browser server uses only the standard library.
2. From the repository root, run `python outputs/MarbleBrowser/browser.py --root E:/MarbleArchive`. Supply the directory containing `recent.db` and `downloads.sqlite`. The download database records absolute paths, so the corresponding drives must be mounted.
3. Open [the gallery](http://127.0.0.1:8765/) in a WebGL2 browser. The local viewer includes PlayCanvas 2.24.4 and a modified SPZ parser for Marble v2 rotations.

See the [browser guide](outputs/MarbleBrowser/README.md) for controls, offline use and building a static website from a list of approved URLs. No archive data or hosted assets are included.

## World scale

The viewer and World Radio multiply the splat coordinates by Marble’s `generation_output.semantics_metadata.metric_scale_factor` around the original camera position. Missing or invalid factors leave the scene at its native scale. The desktop Radio glide scales with the scene. The viewer does not apply a floor offset.

In the single-world viewer, click **Metric** to switch to **Original**. In VR, hold **B** on the right controller to preview the other scale and release to return. Lean or move with the left stick to compare distances. The framing from the origin stays the same.

## World Radio in VR

Push the right stick left or right for a 45° snap turn. Centre it before turning again. This also works in the single-world viewers. In Radio, press **A** or the right grip to advance, or the left grip to go back. In the single-world SOG viewer, **A** still cycles the splat budget.

On entering VR, your current head position becomes the starting point. Your horizontal heading sets forward, keeping the horizon level even if you enter while looking up or down. Radio keeps this reference across worlds.

With camera movement enabled, Radio makes one forward pass per world. It aims halfway to the estimated foreground, using the 8th percentile of sampled splat depths near the centre of the initial view. This estimate can miss obstacles. The trigger pauses and resumes playback and motion. Using the left stick takes over movement for the rest of the current world. The next world resets stick movement and snap turns and restores automatic movement if enabled.

## Archive maintenance

The scripts under `work/` maintain an existing Windows archive. They assume its SQLite schema, paths and collection history. These are operator tools for a particular archive, not a general-purpose installer. Do not launch them against an unrelated archive.

1. The catalogue worker uses `work/catalog.py`, `work/preserve.py` and `work/report.py`. It resumes from page tokens in `E:/MarbleArchive/recent.db`, records public metadata and writes catalogue snapshots. The historical backfill covers pages 1 through 176. Once the main feed ends, the same worker requests public API-generated worlds with the API source inclusion filter. It checkpoints that pass in `api_pages`, preserves raw responses in `metadata/api_pages` and merges public records by world ID. Check the final token in both `pages` and `api_pages` before declaring completion. An empty API listing alone cannot establish public coverage.
2. Run `python -u work/collect_details.py` to collect individual public world responses. The collector spaces API requests one second apart (1.5 seconds while `work/detail-slow-mode` exists), persists rate-limit backoff and saves each complete response under `E:/MarbleArchive/metadata/details`. The `world_details` table in `downloads.sqlite` records the compressed file path, full-resolution URL, thumbnail base and retries. Earlier completed downloads retain their existing JSON sidecars. Keep the metadata directory and database together.
3. Run `python -u work/archive.py` alongside the collector. It reads the saved responses and downloads the files from the CDN. It checks SPZ headers and gzip integrity, computes SHA-256 checksums, and records progress in `downloads.sqlite`. Queue order is image-based SPZs, other or unclassified SPZs, thumbnails for those two groups, text-only SPZs, then remaining thumbnails. Within each stage the downloader selects ready files in model order, starting with 1.1 and 1.1 Plus, then 1.0, 1.0 Draft, 0.1 Plus, 0.1 Mini and remaining labels.
4. The workers use `work/drives.local.json`. Copy `work/drives.example.json` and supply the Windows volume serial numbers in storage order. Only include drives intended for this archive. The downloader uses the metadata drive E after other local disks, followed by mapped shares in configuration order, reserving 20 GB there and 10 GB on each other drive. The collector and downloader require Pillow.
   For a mapped drive, use an entry like `"Z":{"serial":"1234ABCD","share":"\\\\server\\archive"}`. Run the workers in the Windows session where the drives are mapped. The workers check the share path and volume serial and skip an unavailable or mismatched share for five minutes. Restart the file and thumbnail workers after changing the configuration. Run `python work/forecast.py` to check available capacity and the estimate including text-only worlds.
5. After the final catalogue export and initial downloads, run `python work/forecast.py` to estimate remaining non-text storage from model-specific sample sizes. Models without samples use the overall average.
6. Run `python work/test_queue.py` to check ordering without accessing the network or real archive. Run maintenance scripts from the repository root. Create `work/pause-files` to stop only splat and thumbnail downloads while catalogue and detail collection continue. Remove that flag and restart `work/archive.py` to resume from checkpoints. Create `work/pause-archive-only` to stop the collector and downloader after current requests or `work/stop-catalogue` to stop the catalogue.

Only archive and redistribute material you have permission to use. Review metadata before publishing. The viewer includes the [PlayCanvas license](outputs/MarbleBrowser/site/PLAYCANVAS-LICENSE.txt).

### Prioritising liked worlds

Run `python work/likes.py` after catalogue collection to index positive Marble like counts in the local download database. Re-run it after any catalogue changes. The metadata and file workers check this index before each normal batch and select eligible worlds by descending likes, including text-only worlds. They continue the ordinary five stages when no liked items are ready. The forecast lists liked worlds separately because they overlap the non-text target. Its combined storage margin includes outstanding liked text-only splats and thumbnails across the entire catalogue.

### Near-duplicate pilot

Run `python work/dedupe_pilot.py --archive E:/MarbleArchive --model path/to/model_quantized.onnx` with Pillow, NumPy 2, SciPy and ONNX Runtime installed. The model is the [quantised DINOv2 Small ONNX export](https://huggingface.co/Xenova/dinov2-small/blob/c2bb04a/onnx/model_quantized.onnx). The pilot uses a repeatable sample of 5,000 thumbnails and runs on the CPU.

Open `outputs/dedupe-pilot/review.html` to inspect suggested matches. The directory also contains the candidate CSV, embeddings and a summary. Estimated deferred bytes use the sample median full-resolution file size. Thumbnail similarity is evidence for review. Verify the 3D scenes before using the candidates to change preservation priorities. The pilot opens both SQLite indexes read-only.

Use `--sample` to expand the pilot, up to 50,000 thumbnails. Use `--reuse` to supply embeddings from a previous run with the same archive and model. Use `--analyse-only` with the original sample size and seed to repeat the report from saved embeddings.

`python work/audit_dedupe_geometry.py calibration-pairs.csv geometry.csv` checks saved 100k payloads and measures distances in their stored coordinates. Use these measurements to investigate pairs. Judge near duplicates by corresponding rendered views at the resolution you intend to preserve.

### Compare the sample against the catalogue

Run `python -u work/dedupe_catalogue.py` from the repository root with the same environment and model as the pilot. The defaults use the 25,000-world pilot in `outputs/dedupe-pilot-25000`. The worker reuses its embeddings, checkpoints the remaining thumbnails and compares each readable pilot world against the full local index. Rerun the same command to resume. Use `--retry-unreadable` if a drive that was unavailable has come back.

The index, status, summary and `pilot-vs-catalogue.csv` are stored in `outputs/dedupe-catalogue`. The summary counts worlds with matches at each thumbnail cutoff, including worlds with an already saved full-resolution neighbour. These are screening counts for the sampled worlds. Confirm apparent duplicates visually before using the results to choose a keeper.

### Dry-run full-resolution triage

Install `faiss-cpu` in the dedupe environment and run `python -u work/triage_catalogue.py` from the repository root. It uses the existing thumbnail index and checkpoints the neighbour search and thumbnail scoring in `outputs/triage-catalogue`.

`decisions.csv` contains a 50% keep scenario across the catalogue, with slots reserved for worlds lacking indexed thumbnails. `reclaim-candidates.csv` proposes saved full-resolution copies that have a thumbnail match to a selected, already saved world. `download-candidates.csv` ranks selected worlds with unsaved full-resolution files and shows which could fit within the proposed reclaim budget. Download sizes use measured per-model medians. The dry run only writes its reports and caches. Inspect `review.html` and verify candidates before choosing files to remove or download.

After the trial, run `python work/plan_gem_downloads.py --manifest <saved-splat-urls.jsonl>` to price those missing worlds against current configured drive space. The plan keeps the ranking, checks that the full-resolution link was captured, and omits already saved worlds. It uses the configured drive reserves and excludes the metadata drive E and unreliable drive F from the budget.

### Optional parallel thumbnails

While the main downloader is saving priority or unclassified SPZs, run `python -u work/collect_thumbs.py --baseline 1428` from the repository root. Replace 1428 with the recent hourly SPZ rate. The worker checks for downloaded splats missing thumbnails before each batch of up to 60 catalogue entries. It also fetches WebPs for metadata-only and text-only worlds using public URLs from saved metadata. It makes no additional detail API requests. After scanning the catalogue it watches for new downloads and due retries. Restarting skips saved WebPs. In the gallery choose **All worlds** or **Metadata only** to browse these previews. The viewer displays a placeholder when a WebP is unavailable.

### Optional 100k splats

After exporting the full catalogue and collecting public details, run `python -u work/collect_100k.py` alongside the main downloader. It reads saved metadata, checks the compressed SPZs and records paths, point counts and SHA-256 hashes in `downloads.sqlite` under `splats_100k`. Files go in `MarbleArchive/splats-100k/<prefix>/<id>.spz`. The original splats and metadata stay in place.

Starting this worker enables a priority rule in `archive.py`. Restart any older main worker to pick it up. The main queue waits before full-resolution text-only downloads until every catalogue entry has had a 100k attempt. Missing URLs and scheduled retries do not block the next stage. Use `work/pause-100k` to pause this worker or `work/pause-files` to pause all file workers. Remove the flag and relaunch paused workers to resume. Check `outputs/100k-status.txt` and `python work/forecast.py` for progress and space estimates.

Request starts are capped at two per second initially. Every ten minutes, throughput at or above 95% of baseline allows an increase to five per second (via two if recovering from one). Below 90%, the cap halves, rounded down to at least one. HTTP 429 reduces the cap to one and stops new requests for at least 90 seconds, respecting Retry-After. Already issued requests may finish.

See `outputs/Thumb-status.txt` for the current cap and progress. Create `work/pause-thumbs` to stop just this worker. Shared file pauses also apply. Remove the pause flag and rerun the command to resume. The independent worker exits when the main downloader reaches its thumbnail or text stages.
