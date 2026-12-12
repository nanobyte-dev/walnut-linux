> Superseded on 2026-10-19 by docs/HOTPATHS.md; kept unchanged for its history.

# CPU hot paths of the graphics stack across the games

Where the CPU of a frame goes in Mesa nv30, its winsys and ps3rsx, ranked across the suite, from
the same-boot profiling batch of 2026-10-18 (PERF=1 MEM=1, ps3.299 Mesa, kernel 6.12.111+ps3.178,
ps3rsx 0.249; `build/tmp/prof-runs.txt` listed the runs). The two biggest targets that are clear
and safe are implemented as Mesa patches 0033 and 0034, both off by default until a PS3 A/B says
otherwise.

## Method

### The PS3-side text files were not usable

Two problems turned up before any ranking could be made:

- **`perf.folded` and `perf-leaf.txt` hold only a few samples** (1 to 621 per run, from the first
  0.1-2 s), so report.py's `perf_*` columns are wrong for this whole batch (OpenArena 011212 shows
  `perf_unk=100` from a single sample). `perf script` stopped early on the PS3 every time, right
  after `cmd_addr2line_configure ... addr2line configuration failed` in `perf-post.err`.
  `perf-report.txt` and `perf-threads.txt` (perf report) are complete.
- **perf misses every mmap made while the record is disabled.** ps3-bench.sh starts perf with
  `-D -1` during the game's load and enables it at the window; libraries the game dlopens in that
  time (libGLX_mesa and libgallium come in at context creation) get no MMAP2 record, so their
  samples are `[unknown]` in the PS3's own report. In OpenArena 011212 that was 25.7% of the
  game's samples; Luanti, BananaBread, X-Moto and Armagetron lost libgallium the same way.

Both are fixed on the PS3 side since (docs/PROFILING.md, "The 2026-10-18 batch"): perf script
`--no-inline` (it died of SIGPIPE on the missing addr2line command), the load's mmaps tracked by
ps3-bench.sh (ps3-gpu-tools 0.412), and for records without them perfprof.py fills the frames from
the MEM=1 smaps as below; on this batch's perf.data the fixed perf-post.sh gives this tool's class
shares to the tenth.

### Symbolised again on the PC

`games/bench/hotpaths/` reads `perf.data` directly (big-endian PERFILE2, call chains, MMAP2
records with build ids) and symbolises it on the PC:

- the game's maps are perf's MMAP2 records, with the holes filled from the run's `mem/mid.smaps`
  (MEM=1), which has libgallium where perf has nothing;
- user frames: the debug files of the exact versions (build ids match): Mesa's dbgsym debs from
  `build/debs/mesa`, Debian's `libc6-dbg` 2.43-7, the runtime `.so`s for the ELFv1 function
  descriptors (`.opd`); the kernel from the 6.12.111+ps3.178 image's System.map, ps3rsx and drm
  from their `.ko`, placed at the module addresses perf recorded;
- ppc64's call chain stores the link register as the second entry, which duplicates the caller when
  the leaf has saved it already; perf on the PS3 checks that against the CFI, this tool drops the
  entry when it equals the next one or falls in the leaf's own function;
- checked against the PS3's `perf-report.txt`: the same top symbols with the same self shares
  (ps3rsx_shadow_burst 1.73% here against 1.78% there in OpenArena, __memcpy_cell 2.22/2.22%,
  RB_StageIteratorGeneric, Resample_Cubic_C), apart from the samples the PS3 had as `[unknown]`.

Classes are those of report.py (`perf_game`, `perf_mesa`, ...), by the DSO of the sampled
instruction, with libc's memcpy/memset family split out (`libcmem`). nv30's winsys
(nouveau_pushbuf, nouveau_bo, fences) is built into libgallium, so `drm` (libdrm itself) is
nearly empty: the winsys counts as `mesa`.

Hot paths: each sample gets the category of its **innermost Mesa frame that matches a rule**
(scanning from the leaf outwards), so memcpy, kernel and ps3rsx time under a Mesa function counts
for that function's work: `memcpy < u_upload_data` is vertex upload, the kernel under
`pushbuf_flush` is submission, `nouveau_bo_new` under `nouveau_fence_new` is a fence's buffer. The
rules are in `categorize.py`. Cross-game numbers are the **mean over the games of the % of each
game's CPU** (every game weighs the same), with the number of games where the path takes at least
1% (0.5% for single functions).

### Runs used and left out

Webcam photos (60 s and 150 s into each run) checked for every run:

| Run | Picture | Used |
|---|---|---|
| openarena 011212 (PERF+MEM) | loading at 60 s (warm-up), gameplay at 150 s | yes, the OpenArena profile |
| openarena 001600, 003017 (PERF) | gameplay | cross-check only: no MEM smaps, but perf had Mesa's maps there; class shares within 1% of 011212 |
| openarena 001126, 002131, 002559, 003614 | gameplay | overhead runs, no profile |
| armagetronad 004040 | gameplay at 60 s, **black screen with a cursor at 150 s** | **no**: samples only in the first 20 s of the 120 s window (3973 + 502, then none) |
| openttd 011738 | **main menu with the survey dialog**, not gameplay | **no**, and perf recorded no samples |
| dsda-doom 005026 | gameplay | **no**: perf recorded no samples (`perf_win` empty) |
| classicube, etr, luanti, neverball, quakespasm, sauerbraten, xmoto, yquake2 | gameplay (QuakeSpasm dark but in the level) | yes |

So 9 games: OpenArena, ClassiCube, ETR, Luanti, Neverball, QuakeSpasm, BananaBread, X-Moto, Yamagi
Quake II. perf's overhead on fps is within the noise here: OpenArena 50.7, 50.5, 52.7 fps profiled
against 52.7 and 50.2 without (and 52.9, 54.2 with the stall recorder).

## Per game: CPU by class

% of the game process's samples (all its threads) in the window. `cpu` = threads busy on average
(samples / 499 Hz / window); `gfx` = samples with a Mesa frame on the stack or a ps3rsx/drm leaf
(the whole graphics stack, game-side GL calls included); `xorg` = Xorg's samples as % of the game's.

| Game | fps | cpu | game | mesa | drm | kgpu | kernel | libc mem* | libc | other | gfx | xorg |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| OpenArena | 52.7 | 0.73 | 23.2 | 27.3 | 0.0 | 4.7 | 10.8 | 3.7 | 3.2 | 27.0 | 39.7 | 3.8 |
| ClassiCube | 43.4 | 0.38 | 16.1 | 41.3 | 0.1 | 8.0 | 18.0 | 1.1 | 3.7 | 11.6 | 65.0 | 7.5 |
| ETR | 56 | 0.81 | 13.1 | 15.5 | 0.0 | 3.0 | 8.1 | 4.0 | 10.6 | 45.6 | 23.6 | 3.6 |
| Luanti | 45 | 1.00 | 44.7 | 14.8 | 0.0 | 2.5 | 13.6 | 6.2 | 7.8 | 10.4 | 21.0 | 3.0 |
| Neverball | 80.5 | 0.40 | 10.1 | 40.9 | 0.1 | 8.6 | 13.1 | 2.8 | 10.1 | 14.3 | 60.8 | 12.2 |
| QuakeSpasm | 74.4 | 0.51 | 24.3 | 42.9 | 0.1 | 5.5 | 14.0 | 0.8 | 6.3 | 6.2 | 60.5 | 9.5 |
| BananaBread | 22.1 | 1.10 | 7.3 | 72.0 | 0.1 | 3.6 | 6.2 | 0.8 | 2.6 | 7.5 | 80.3 | 1.6 |
| X-Moto | 154 | 0.91 | 39.9 | 22.0 | 0.1 | 3.6 | 9.1 | 6.4 | 7.6 | 11.2 | 39.0 | 11.0 |
| Yamagi Quake II | 55.3 | 0.69 | 30.5 | 24.6 | 0.1 | 3.8 | 11.4 | 2.7 | 5.5 | 21.4 | 38.1 | 6.0 |

What `other` is: OpenAL and libdeflate in OpenArena (17% and 5%), freetype + harfbuzz (29%) and
SFML audio in ETR, LuaJIT in Luanti. The game process's `kernel` time is mostly system calls:
DRM ioctls 4.7% on average, read/poll/futex 3.8%, mmap/munmap 1%. Xorg's own CPU (6.5% of the
games' on average) is a third kernel and a sixth its own code; its glamor/ps3rsx part is small
(shadow_restore 0.18%, the channel switch back to the game).

## Cross-game ranking of the graphics hot paths

Mean % of a game's CPU, number of games at 1% or more, and per game:

| Hot path (innermost Mesa frame) | mean | games | OA | CC | ETR | Lu | NB | QS | Sb | XM | YQ2 | what is under it |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| st/mesa per-draw state (`st_prepare_draw`, `_mesa_update_*`, texture state, ff programs, u_vbuf bookkeeping, buffer binds) | 13.1 | 9 | 15.1 | 18.3 | 8.2 | 7.5 | 22.6 | 12.4 | 8.6 | 12.6 | 12.5 | own code 11.1 |
| **vertex format translation** (u_vbuf `generic_run`, SNORM8 unpack) | 5.7 | 2 | 0.1 | 0 | 0 | 0 | 0 | 6.1 | **44.9** | 0 | 0 | own code |
| **submission** (`pushbuf_flush`: the pushbuf ioctl) | 5.4 | 9 | 5.3 | 8.4 | 3.4 | 3.1 | 10.3 | 5.6 | 4.3 | 4.3 | 4.1 | ps3rsx 3.9, kernel 1.3 |
| GL API entry and immediate mode (`_mesa_*`, dispatch stubs) | 5.0 | 9 | 2.4 | 5.1 | 2.9 | 2.5 | 6.7 | 15.3 | 2.8 | 2.1 | 5.0 | QuakeSpasm: glBegin/glTexCoord2f/glVertex2f ~10% |
| nv30 state validation (`nv30_state_validate` and its `*_validate`) | 3.6 | 9 | 4.1 | 6.3 | 2.3 | 2.1 | 6.0 | 3.2 | 2.3 | 3.2 | 2.7 | own code |
| **buffer allocation and free** (`nouveau_bo_new`/`_ref`) | 2.4 | 8 | 1.8 | 6.3 | 0.9 | 1.0 | 1.9 | 3.8 | 2.2 | 1.5 | 2.5 | kernel 1.3, ps3rsx/drm 0.8 |
| winsys bookkeeping (`pushbuf_kref`, `pushbuf_validate`, bufctx, fence refs) | 2.2 | 8 | 1.9 | 5.9 | 0.9 | 1.4 | 2.7 | 1.8 | 1.7 | 1.4 | 1.6 | own code |
| vertex/index upload (`u_upload_data`, min/max index scans) | 1.9 | 4 | 3.4 | 0.2 | 2.3 | 0.4 | 0.9 | 0.8 | 0.9 | 5.9 | 2.7 | memcpy 1.1 |
| swap and present (DRI3) | 1.9 | 7 | 1.2 | 2.2 | 0.9 | 1.0 | 3.5 | 2.8 | 0.5 | 3.5 | 1.6 | kernel 1.0 (X round trips) |
| Gallium HUD (the bench harness's) | 1.3 | 5 | 0.8 | 1.8 | 0.7 | 0.7 | 2.3 | 1.8 | 0.3 | 2.3 | 1.1 | number formatting |
| nv30 draw emit (`nv30_draw_vbo`) | 1.2 | 3 | 1.4 | 4.2 | 0.4 | 0.6 | 1.3 | 0.7 | 0.5 | 0.4 | 0.8 | own code |
| **query result wait** (`nv30_query_result` spin) | 1.2 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | **10.3** | 0 | 0 | own code: a busy loop |
| texture upload (transfer map, texstore, pack) | 1.0 | 3 | 0.7 | 1.8 | 0.1 | 0.1 | 0.8 | 3.4 | 0.3 | 0.2 | 1.8 | |
| buffer map (`nouveau_bo_map`, staging) | 0.6 | 2 | 0.4 | 3.1 | 0 | 0 | 0.1 | 1.0 | 0 | 0 | 0.9 | kernel |
| fence wait | 0.6 | 2 | 0.4 | 1.2 | 0.1 | 0.3 | 1.2 | 1.0 | 0 | 0.7 | 0.7 | kernel |
| fragment program constants (0031) | 0.2 | 0 | 0.1 | 0.1 | 0.1 | 0.2 | 0.3 | 0.4 | 0.2 | 0.3 | 0.1 | |

Top single functions (self time; memcpy counted at its Mesa caller), mean % and games at 0.5%+:

| Function | mean | games | notes |
|---|---|---|---|
| util_format_r8g8b8a8_snorm_unpack_rgba_float | 2.5 | 2 | BananaBread 18.2, QuakeSpasm 4.5 |
| util_format_r8g8b8_snorm_unpack_rgba_float | 1.8 | 1 | BananaBread 16.4 |
| ps3rsx_shadow_burst (kernel) | 1.3 | 9 | the software context switch's per-word parse of every push |
| nv30_query_result | 1.1 | 1 | BananaBread 10.3 |
| nv30_state_validate | 1.1 | 9 | ClassiCube 3.0 |
| memcpy < u_upload_data | 1.1 | 4 | X-Moto 5.3, ETR 1.9: client vertex arrays |
| nv30_draw_vbo | 1.0 | 6 | ClassiCube 3.9 |
| _mesa_update_texture_state | 0.9 | 5 | fixed-function texture state per state change |
| generic_run | 0.9 | 2 | the translate loop around the unpacks |
| nv30_vbo_validate | 0.7 | 3 | |
| u_vbuf_draw_vbo | 0.6 | 7 | |
| pushbuf_kref | 0.6 | 5 | |
| ps3rsx_shadow_restore (kernel) | 0.6 | 4 | channel switches (Xorg/game) |
| util_set_vertex_buffers_mask | 0.6 | 1 | ClassiCube 2.9 |
| st_prepare_draw | 0.5 | 3 | |

Inclusive, for scale: `glXSwapBuffers` 9.0% on average (Neverball 18, ClassiCube 16), mostly the
flush it does; `pushbuf_flush` 6.4% (9 games); `nv30_draw_vbo` 6.9%; `st_prepare_draw` 5.7%;
`nv30_context_kick_notify` 0.9%, of which `nouveau_fence_new` 0.7.

## Targets

Estimated savings are % of each game's CPU, from the profile shares and what the change removes.
Where the time sits on the game's render thread and the game is CPU-bound, a frame gets that much
shorter; X-Moto (154 fps) and Neverball (80) have headroom already, BananaBread (22 fps), Luanti
(45) and ClassiCube (43) don't.

1. **u_vbuf's SNORM8 vertex conversion** (implemented: 0033, `NV30_TRANSLATE_LUT`, measured and on by default, `=0` turns it off; BananaBread (Debian's cube2) 25.9 -> 39.6 fps, +53%, same-boot PS3 A/B, 2026-10-18). nv30 has no
   signed 8-bit vertex type (RSX: S1, F, SF, UB, S32K, CMP, UB256), so u_vbuf turns
   GL_BYTE-normalized normals and tangents into 32-bit floats on every draw, for the whole index
   range, static VBOs included. translate_generic does that with the format's unpack function and
   an emit function per vertex and attribute, and every byte passes an integer-to-float
   conversion, which the PPE does through memory (store, load into an FPR, a load-hit-store stall
   of tens of cycles per component). BananaBread: 44.9% of its CPU, QuakeSpasm 6.1%. A table per
   channel removes the conversions and the calls: estimate 35-40% of BananaBread's CPU, 4-5% of
   QuakeSpasm's. A later step would cache the converted copy of a static buffer instead of
   converting it again each draw (needs write tracking on the buffer).
2. **The submission ioctl in ps3rsx** (second round: ps3rsx `shadow_fast`, below). 5.4% on average in all 9 games:
   `ps3rsx_shadow_burst` parses every pushed word into the channel's state shadow (1.3), the
   restore at channel switches (0.6), `ps3rsx_validate` (0.4), the copy of the push (0.3) and
   the reservation lock (0.3). Candidates: a table-driven method classifier in the burst, skipping
   the restore when the GPU's channel didn't change, fewer and larger submissions (0027's adaptive
   kick decides how many). Estimate 2-3% per game. Needs ps3rsx work and its own A/B.
3. **Per-draw state work in st/mesa and nv30** (diffuse; earlier rounds 0016-0025 took the nv30
   part down). st-validate 13.1 + nv30-validate 3.6 + winsys bookkeeping 2.2 + draw emit 1.2,
   about 20% together, spread over dozens of functions of 0.2-1% each. The biggest single ones:
   `_mesa_update_texture_state` (0.9, 5 games), `nv30_state_validate` self (1.1, 9 games),
   `util_set_vertex_buffers_mask` (ClassiCube 2.9), `pushbuf_kref`/`pushbuf_validate` (0.9, 0017's
   area). No single patch takes more than about 1% here; the lever is fewer draws in the games
   (ClassiCube's chunk merging showed that) and immediate mode out of QuakeSpasm's 2D path (~10%).
4. **A buffer allocation and free per fence** (implemented: 0034, `NV30_FENCE_BO_POOL=N`). Every
   fence makes a 4 KiB GART buffer for the kernel to block on, and nv30 makes a fence per
   submission: `nouveau_fence_new` 0.7% and the frees under `_nouveau_fence_ref` 0.6% on average,
   all 9 games, mostly kernel time (GEM create/close, drm_mm placement). 0027's adaptive kick makes
   more submissions, so more of these. Recycling the buffers of signalled fences: estimate 1-1.5%
   per game (BananaBread 2.1, ClassiCube and Neverball 1.6 today).
5. **BananaBread's occlusion query wait** (second round: Mesa 0035 `NV30_QUERY_WAIT`, cube2 0010
   `oqwaterlag`, below). `nv30_query_result` spins on the report
   word with nothing in the loop: 10.3% of BananaBread's CPU. The wait itself is the GPU's, so
   the frame doesn't get shorter, but the spinning thread takes issue slots from the PPE's other
   hardware thread. A short spin, then `HMT_low` (`or 1,1,1`) or a yield, would give them back.
   Estimate 5-10% of BananaBread's CPU, uncertain fps effect.

Smaller ones, for later: the staging buffer per texture upload (`nv30_miptree_transfer_map`:
ClassiCube 5.4, QuakeSpasm 2.2, Yamagi 1.7; second round: Mesa 0036 `NV30_STAGING_POOL`); client
vertex arrays copied per draw (`u_upload_data` memcpy: X-Moto 5.5, second round: xmoto 0004
`XMOTO_GL_STREAM`; ETR 2.3) and the
min/max scans of client index arrays (`vbo_get_minmax_index_mapped`: OpenArena 1.3, Yamagi 1.0; the
index side is 0030's); the Gallium HUD costs 1.3% in bench runs only (number formatting), not in
play. 0028 (index fencing) shows as `nouveau_fence_ref < nv30_state_validate`, 0.3% in 2 games;
0031's fragment program constants are down to 0.2%.

## Implemented

Both in `build/work/mesa`, exported as `mesa/patches/0033-*` and `0034-*`, built into
`build/debs/mesa` (26.2.4-1+ps3.407), not published, not on the PS3. (Installed on the PS3 since and
measured, "Measured on the PS3" below.)

**0033 translate: 8-bit vertex attributes to floats through a table (`NV30_TRANSLATE_LUT`, on by default since the PS3 measurement: BananaBread +53% steady fps, 25.9 -> 39.6; `NV30_TRANSLATE_LUT=0` is the off switch).**
In translate_generic, an element whose input is a plain 8-bit array format with identity swizzle
(R8 to R8G8B8A8; UNORM, SNORM, USCALED, SSCALED) and whose output is R32..._FLOAT with as many
channels gets a table per channel, 256 entries holding the bits that the format's own unpack
function returns for each byte value. The per-vertex loop then does one table load and one store
per channel, no float conversion, no calls. Bit-identical by construction; checked on the PC by
building translate_generic with the generated format tables and running all 16 formats through
`run`, `run_elts`, `run_elts16` and `run_elts8` (index clamping, two buffers, mixed with copied
attributes) with the switch off and on (then `=1`, now the default): identical output, and the table path taken for all 16
formats when on, never when off. llvmpipe can't show it (it fetches SNORM8 itself, no u_vbuf).

**0034 nouveau: recycle the wait buffers of deleted fences (`NV30_FENCE_BO_POOL=N`).** Up to N
(at most 32) buffers of deleted fences go into a pool on the screen's fence list and the next
fences take them instead of allocating. A fence is deleted only once signalled (the fence list
holds a reference from its emit until then) or if it was never emitted, so no batch the GPU still
runs references a recycled buffer; the fence emit only references the buffer in the batch, its
contents are never written or read. The pool has its own lock (nouveau_fence_new runs both with
and without the fence list's lock held) and is drained before the screen's device goes away.
Compiles; only the PS3 can test it.

## A/B on the PS3

Install `build/debs/mesa` (26.2.4-1+ps3.407) the usual way (`make deploy` of the Mesa debs),
`make bench-push` (client.sh passes the switches; selftest.py covers it). run.sh's `ENVS` tokens
`NV30_X=V` reach the game as `NV30_X=V` (client.sh writes `genv=` into bench.txt, report.py shows
`base@translate_lut0`). Same boot, interleaved, desktop stopped, as always:

    # the translate table (on by default; =0 is its off switch, shown as base@translate_lut0):
    # BananaBread and QuakeSpasm are the games that use SNORM8 attributes
    ENVS="- NV30_TRANSLATE_LUT=0" /var/tmp/bench/run.sh bench sauerbraten base 3
    ENVS="- NV30_TRANSLATE_LUT=0" /var/tmp/bench/run.sh bench quakespasm base 3

    # the fence buffer pool: every game submits, so a spread of them
    ENVS="- NV30_FENCE_BO_POOL=16" /var/tmp/bench/run.sh bench classicube base 3
    ENVS="- NV30_FENCE_BO_POOL=16" /var/tmp/bench/run.sh bench neverball base 3
    ENVS="- NV30_FENCE_BO_POOL=16" /var/tmp/bench/run.sh suite base 1

    # both, with a profile to see the paths go (profiles are for profiles, not fps)
    PERF=1 MEM=1 ENVS="- NV30_FENCE_BO_POOL=16" /var/tmp/bench/run.sh bench sauerbraten base 1

    python3 /var/tmp/bench/report.py /var/tmp/ps3-bench/<run dirs>...

Look at the webcam photos of every run (wrong pixels from 0033 would show as lighting or shading
differences on BananaBread's and QuakeSpasm's models; there shouldn't be any). For the profiles,
pull with `make bench-pull PERFDATA=1` and run the PC tools below: the PS3's perf.folded is still
the broken one.

## Second round (2026-10-18): the next targets

From the same profiles (BananaBread 012658, ClassiCube 004514, X-Moto 013240), with the games'
own frames now symbolised too (their deb and -dbgsym of the profiled build, `EXTRA_DEBS` of
symroot.sh) and `stacks.py` for the stacks around a function. Everything is behind a switch
that is off by default; nothing of it has run on the PS3 yet.

### BananaBread's query wait: the water reflections (Mesa 0035, cube2 0010)

All of the 10.3% in `nv30_query_result` comes from one place: `gl_drawframe > drawreflections >
checkquery > glGetQueryObjectuiv`. `queryreflections` issues an occlusion query per water surface
right after the world geometry; a few passes later in the same frame `drawreflections` asks for
its result (with the default `oqwater 2`, whenever last frame's query found the water hidden, the
usual case on cave) and the GPU, still behind on the frame, hasn't written it. The world's own
queries (rendergeom) are last frame's and never wait (0.15%). So it is both: the engine waits for
the GPU in the middle of a frame, and Mesa waits by spinning.

- **Mesa 0035 `NV30_QUERY_WAIT=US`** (unset: spin as before). A query's end holds the context's
  current fence, which the query's kick emits after the report. A wait spins at most US
  microseconds at low SMT priority (`or 1,1,1`), then sleeps in the kernel on that fence
  (`nouveau_fence_wait`, ps3rsx's `GEM_CPU_PREP`, which its fence timer wakes within 250 us),
  then spins on what is left with `sched_yield` (the kernel's fence follows the FIFO, which may
  be a little ahead of the 3D back end writing the report). Same result, same pixels; the frame
  waits as long (or up to ~250 us longer per wait), but the PPE's other thread gets the core
  meanwhile. Expected: BananaBread's CPU down by most of the wait (10% in this profile, more
  now that 0033 made its CPU side faster); fps unchanged or slightly better if another thread
  (Xorg, audio, the SPE skinning feeder) was starved. `0` sleeps at once; `50` keeps short
  waits spinning.
- **cube2 0010 `oqwaterlag 1`** (0: as before). This frame's water query counts only if its
  result is in (GL_QUERY_RESULT_AVAILABLE); until then the reflection passes keep last frame's
  verdict (skipped while the water stayed hidden) and `renderwater` draws the surface (hidden
  water shows nothing through the depth test). The frame no longer stops for the GPU, so CPU and
  GPU overlap there. Not pixel-identical in one case: the first frame water shows again after
  being hidden has the reflection it had when it was last drawn (one frame, then it is current).
  The stock engine's `oqwait 0` is the other way round (every late query counts as visible, so
  the reflection passes run whenever the GPU is behind: correct pixels, two extra scene passes):
  recipe variant `oqnowait`, for comparison. Expected for oqlag: most of the 10% wait gone from
  the frame, up to that much more fps if the GPU keeps up.

### ClassiCube's texture uploads (Mesa 0036)

`glTexSubImage2D` every frame (the animated water and lava tiles): `nv30_miptree_transfer_map`
made a new staging buffer for each, `nouveau_bo_new` (GEM create, 1.6%) and `nouveau_bo_map`
(an mmap, 3.0%: the ppc64 slice search and VMA setup in the kernel), and the fence work after the
copy freed it (munmap 2.4%, GEM close 0.7%): **8.6% of ClassiCube's CPU** in total.

- **Mesa 0036 `NV30_STAGING_POOL=N`** (N up to 32; 0, the default: off). Write-only uploads up to
  256 KiB take a buffer of their power-of-two size class (4 KiB at least) from a screen-wide pool
  of idle buffers that are still mapped; the fence work that freed the buffer gives it back
  instead. Only buffers whose fence signalled are in the pool (none is in a batch the GPU still
  runs), so it is written without a wait; uploads that read keep their own buffer (their map
  waits for the GPU's copy into it). At most N buffers and 2 MiB of GART, oldest freed first,
  emptied with the screen. The copies are the same, so are the pixels. Expected: ClassiCube
  -7 to -8% CPU, QuakeSpasm and Yamagi -1.5 to -2%; fps only where CPU-bound (ClassiCube is
  GPU-bound now, see below).

### X-Moto's client arrays (xmoto 0004)

All of `u_upload_data`'s 5.5% is xmoto's own batches (0001), drawn from a client array that Mesa
copies at every draw; 3.9 of it is the minimap: `renderMiniMap > drawCircle`, a circle of 8
segments per sprite entity in the minimap's box (933 a frame in the credits replay, ~17000 batch
vertices). The copy goes into GART, which ps3rsx maps cacheable (ordinary RAM, IOMMU-coherent).

- **xmoto 0004 `XMOTO_GL_STREAM=1`** (0: as before). The batch is written straight into a 2 MiB
  GL_STREAM_DRAW buffer, mapped with glMapBufferRange (write, unsynchronized, invalidated range,
  explicit flush) from a batch's first vertex to its draw, which sources the buffer at the
  batch's offset: the vertices are written once, where the GPU reads them. When the next batch
  may not fit, the buffer gets new storage (glBufferData NULL), so nothing the GPU may still
  read is written again; nothing else reaches the GL while it is mapped (every other call draws
  what is pending first). Same vertices, order and draws. In nv30 an unsynchronized map of a
  GART buffer is the buffer's own mapping, no staging. Expected: -4 to -5% CPU (the memcpy and
  u_upload_alloc; a map and unmap per batch, which in nv30 is no ioctl). The llvmpipe check
  `xmoto/test/glbatch-test.sh` draws a random scene through the layer for 400 frames (about 950
  batches and one buffer renewal a frame): the same pixels with and without, no GL errors. X-Moto has
  fps headroom (154), so this is CPU for the rest of the system.

### ClassiCube's batching measured slower: GPU-bound

Same boot, 2 runs each (063141..064319): base (our 0001+0002, `CC_GL_CHUNKS=2`) 47.3 fps at 83%
CPU, `gloff` (CC_GL=0, upstream's drawing) 49.4 fps at 161% CPU. Profiled again in the same boot
(PERF=1, Mesa ps3.408, runs 100447 base and 101011 gloff, batch11): steady 48.4 against 50.3 fps.
report.py's shares (game 15.7% against 9.5%, Mesa 42.8 against 57.7) read as if the batching moved
CPU from Mesa into the game, but they are shares of very different totals. In CPU time per frame
(samples / 499 Hz / frames in the perf window):

| ms of CPU per frame | base (batching) | gloff (upstream) |
|---|---|---|
| all of the game process | **8.5** | **17.1** |
| game (ClassiCube's own code) | 1.33 | 1.62 |
| Mesa | 3.62 | 9.86 |
| ps3rsx and drm (kgpu) | 0.72 | 2.26 |
| kernel | 1.47 | 1.74 |
| st/mesa per-draw state | 1.61 | 4.06 |
| submission ioctl | 0.75 | 2.47 |
| nv30 validation | 0.60 | 2.20 |
| GL API entry | 0.43 | 1.24 |
| nv30 draw emit | 0.33 | 1.22 |
| frame time | 20.7 | 19.9 |

Every class goes down with the batching, the game's own code too (1.33 against 1.62 ms): nothing
moved into the game, Mesa's part just shrank by 6.2 ms a frame (the submission and ps3rsx by
another 2.2). With the batching the game process is busy 8.5 ms of a 20.7 ms frame and waits the
other 12 (its biggest visible wait is the swap's fence, `dri3_swap_buffers > nouveau_fence_wait`,
as in the 004514 profile); without it, busy 17.1 of 19.9. So base is GPU-bound and the GPU needs
longer for base's frame than for upstream's (20.7 ms or more against at most 19.9). What costs the
GPU is chunks2 itself: drawing all faces of a chunk part in one draw also draws the face
directions upstream skips on the CPU (faces turned away from the camera), 75% more indices on the
host count (545k against 310k a frame), all transformed by the RSX's vertex units before it culls
them. The pointer and state savings (0001: 2672 calls a frame instead of 5127, the same draws and
indices) cost the GPU nothing.

Recommendation: `CC_GL_CHUNKS=1` (the faces upstream draws, neighbouring ranges merged: ~770
draws instead of 1107, no extra indices) as the default instead of 2, if the PS3 A/B below
confirms it: expected about gloff's fps or a little more (the GPU work of upstream, which was
nearly CPU-bound at 17.1 of 19.9 ms) with CPU between base's and gloff's (the per-draw work
scales with 770 draws against 294 and 1107; the per-call savings of 0001 stay). chunks2 stays for a view where the CPU is the limit. Until then, nothing to turn off:
the batching is a 4% loss at half the CPU, which the rest of the system gets.

### ps3rsx's submission path (ps3rsx `shadow_fast`)

Under `ps3rsx_ioctl_gem_pushbuf` (ClassiCube 7.9% of its CPU, BananaBread 3.9, X-Moto 4.0) the
biggest leaf is `ps3rsx_shadow_burst` (1.95, 0.85, 0.93), then `ps3rsx_validate`, the restore at
channel switches (0.26-0.62), the push copy and the reservation locks. An instruction histogram of
shadow_burst (ClassiCube) put ~40% of it in the copy/2D object path (the row multiply redone per
word, two read-modify-writes of bitmap words per word) and ~45% in the vertex program and
constant upload windows (`vp_ptr`/`vp_word` loaded and stored through memory every word, the
slot's set and dirty bits set again for every word of a slot): load-hit-store stalls on the PPE.
The restore is already skipped while the same channel keeps the GPU (`last_chan`); it runs at
every game/Xorg alternation.

- **ps3rsx `shadow_fast`** (module parameter, bool, 0644, default off; ps3rsx 0.250).
  `burst_fast()` replays a burst by runs of methods of one kind (a table `run3d` built at load):
  3D state runs as a copy and one mask OR per bitmap word, the upload windows with the pointer
  and word in registers and each slot's bits set once, copy/2D objects with the row computed once
  and runs split at their side-effect methods (0x100; 0x328 for M2MF, 0x40c for SIFM) and 0x410.
  `restore_fast()` emits the same restore stream in the same order, walking the bitmaps a word at
  a time inline and comparing slots as two u64. The old code stays the default path. It is read
  at every burst and restore and both leave identical state, so it can be flipped at runtime:
  `echo 1 | sudo tee /sys/module/ps3rsx/parameters/shadow_fast` (the bench's ENVS token
  `PS3RSX_SHADOW_FAST=1` does it per run).
- Equivalence, `ps3rsx/test/` (`make && make run`): shadow.c built in userspace twice (slow and
  fast path) and fuzzed with Mesa-like pushes (binds of every object, host methods, inc and
  non-inc bursts, upload pointers in and out of range and near 2^32, runs across every split
  point, all subchannels), plus whole submits on 3 channels as submit.c runs them (sync, restore
  with overflow, take_restored, pushes, take, kernel-copy writes, forgotten GPU state): 38M
  burst/push cases and 3.8M submits on x86, under ASan/UBSan and on big-endian ppc64 (qemu), the
  shadow structs and the restore buffers identical after every step; 14 of 15 planted bugs were
  caught (the 15th changes nothing).
- Expected (ppc64 instructions per payload word, `ps3rsx/test/count.sh`): 2D runs -51%, vertex
  program uploads -77%, constants -69%, short 3D state runs -35%, one restore -56%; weighted by the
  histogram ~60% of shadow_burst's instructions, more in cycles (the removed work is the
  load-hit-store kind). Per game ~0.6-1.5% of the CPU (ClassiCube's shadow_burst 1.95 -> ~0.8,
  restore ~-0.3). Less than the 2-3% target: validate, the push copy and the reservation locks are
  untouched. A follow-up for the restore (only what other channels changed since this one ran, a
  per-channel stale bitmap) needs a wider proof and is not done.

### Packages and the PS3 A/B

Built, not published, not on the PS3 (`~dev`: the trees had other sessions' uncommitted work):

| Package | Version | Where |
|---|---|---|
| Mesa (0035, 0036; 0033 on, 0034 off as before) | 26.2.4-1+ps3.416~dev20261018095833 | build/debs/mesa |
| cube2 (0010) | 0.0.20201229+dfsg-1+ps3.355~dev20261018095655 | build/debs/cube2 |
| xmoto (0004) | 0.6.3+repack-1+ps3.362~dev20261018101055 | build/debs/xmoto |
| ps3rsx for 6.12.111+ps3.433.dev20261018083616 (both flavours) | 0.250~dev | build/debs/ps3rsx-ps3, -debug |
| ps3rsx for 6.12.111+ps3.419 (both flavours) | 0.250~dev | build/tmp/ps3rsx-k419 (not build/debs: deploy.sh publishes everything there to ps3-dev, and this meta package's later stamp would outrank 433's) |

Install the Mesa, game and module debs the usual way, then `make bench-push` (selftest.py covers
the new tokens).

Same boot, interleaved, desktop stopped, webcam photos checked as always:

    # BananaBread: the Mesa sleep (pixels the same), the engine's lag, the stock oqwait 0
    ENVS="- NV30_QUERY_WAIT=0 NV30_QUERY_WAIT=50" /var/tmp/bench/run.sh bench sauerbraten base 3
    /var/tmp/bench/run.sh bench sauerbraten "base oqlag oqnowait" 3
    # ClassiCube: the staging pool, and the batching's chunk mode (GPU-bound)
    ENVS="- NV30_STAGING_POOL=16" /var/tmp/bench/run.sh bench classicube base 3
    /var/tmp/bench/run.sh bench classicube "base chunks1 gloff" 3
    # QuakeSpasm and Yamagi upload textures too
    ENVS="- NV30_STAGING_POOL=16" /var/tmp/bench/run.sh bench quakespasm base 3
    # X-Moto: the stream buffer (look for missing or flickering minimap dots and sprites)
    /var/tmp/bench/run.sh bench xmoto "base stream" 3
    # ps3rsx: the parameter flips at runtime, so the A/B needs no reload (sudo -n)
    ENVS="- PS3RSX_SHADOW_FAST=1" /var/tmp/bench/run.sh bench classicube base 3
    ENVS="- PS3RSX_SHADOW_FAST=1" /var/tmp/bench/run.sh suite base 1
    # profiles of the new paths (for the CPU shares, not for fps)
    PERF=1 MEM=1 ENVS="NV30_QUERY_WAIT=0" /var/tmp/bench/run.sh bench sauerbraten base 1
    PERF=1 MEM=1 ENVS="NV30_STAGING_POOL=16+PS3RSX_SHADOW_FAST=1" /var/tmp/bench/run.sh bench classicube base 1

`ENVS` tokens `PS3RSX_NAME=V` are new (client.sh, report.py, selftest.py): the value goes to
`/sys/module/ps3rsx/parameters/name` for that run and the old one back after it, bench.txt gets
`kparam=`, report.py shows `base@rsx_shadow_fast1`. The NV30_* tokens show as `base@query_wait0`,
`base@staging_pool16`.

## Measured on the PS3 (2026-10-18, dated note)

Same-boot rows in games/bench/results/ (row = fps.csv row), all with the 10 ms kicker; single runs
where it says so:

| Change | Result | Row | Verdict |
|---|---|---|---|
| 0033 `NV30_TRANSLATE_LUT` | BananaBread 25.9 -> 39.6 steady, low1 18.3 -> 26.9 (x2) on the spectator demo of that night; QuakeSpasm 91.0/90.8 against 90.9/91.0, CPU about -3% | 57, 58 | on by default; not re-measured on the first-person demo used since row 64 |
| 0034 `NV30_FENCE_BO_POOL=16` | ClassiCube 48.4 both ways | 58 | neutral, stays off |
| 0035 `NV30_QUERY_WAIT=200` | BananaBread 45.6 against 25.0 in one run, then 23.0/33.4 against 26.0/37.9 in the interleaved repeat; CPU lower with it | 64, 65 | no fps gain, stays off; the first-person demo's run-to-run spread needs more rounds for small A/Bs |
| cube2 0010 `oqwaterlag` | 39.4 steady / 43.5 smooth against base 25.0 / 30.3, one run | 64 | promising, repeat needed |
| 0036 `NV30_STAGING_POOL` | ClassiCube same fps, CPU -4% | 64 | neutral in fps |
| ClassiCube `chunks1` | 50.9 against 48.4 (base, `CC_GL_CHUNKS=2`), +5%, one run | 64 | the recommendation above holds so far; repeat x3 before changing the default |
| xmoto 0004 `XMOTO_GL_STREAM` | 163.1 against 160.4, longest frame 146 against 404 ms | 64 | small gain, fewer hitches; repeat |
| ps3rsx `shadow_fast` | not run: its modules are built for kernels .433 and .457 | - | next boot |

The Mesa ps3.416~dev and ps3rsx 0.250~dev builds in the table above ran on the PS3 for rows 64-65
(Mesa) or not at all (ps3rsx 0.250, which needs its kernel).

## Reproducing the analysis on the PC

    games/bench/hotpaths/symroot.sh                      # build/tmp/hotpaths-sym: debug files, System.map, modules
    for d in build/bench/<run dirs>; do
        python3 games/bench/hotpaths/analyze.py $d build/tmp/hotpaths/$(basename $d).pkl
    done
    python3 games/bench/hotpaths/categorize.py build/tmp/hotpaths/*.pkl   # the tables above
    python3 games/bench/hotpaths/stacks.py callers <pkl> '^nv30_query_result$' 8   # who calls it

`symroot.sh` takes the versions as arguments (Mesa, kernel release, ps3rsx; the defaults are this
batch's) and `EXTRA_DEBS` (the game's deb and -dbgsym of the profiled build, for its own
frames); runs need MEM=1 for the Mesa maps (or a record started before Mesa loaded). Delete
`build/tmp/hotpaths*` afterwards.

## Design of the two dropped patches: fewer submissions (Mesa 0041, 0042)

Moved here from docs/HOTPATHS.md, where they were described as in the series. Both measured neutral and are not
in it. The text is as it was written.

**0041 nouveau: submit for deferred frees only past a set count (`NV30_FENCE_WORK_KICK=N`).**
`nouveau_fence_work()` queues a function to run once a fence signals (the staging memory of an
upload, a destroyed buffer's storage) and submitted the fence's batch as soon as more than 64 waited
on it, to bound the memory they hold. The threshold is now a field of the fence list (64 by default,
so nv50 and nvc0 are as before), from `NV30_FENCE_WORK_KICK` on nv30; 0 never submits for it. The
frees then wait for the next submission there is anyway (0027's at a draw once the GPU caught up and
enough is queued, a flush, a full push buffer) and hold their memory until then: at most a frame's staging copies and
orphaned buffers. Same commands in the same order, in fewer submissions.

**0042 nv30: submit a query's batch when its result is wanted, not at its end (`NV30_QUERY_KICK`).**
1 (the default) submits at the end of every query, as upstream. 0 submits nothing there: a result
check that finds the report not written submits the batch first, if that hasn't happened
(`nouveau_fence_flush` on the fence that was current at the query's end), whether the caller waits
or only polls, so `GL_QUERY_RESULT_AVAILABLE` loops get their answer; nvc0 does the same. 2 is 0
plus a submission at the end while the GPU has finished everything before (0027's test, one read of
the fence notifier), so a query never leaves the GPU idle that the old submission would have fed.
The 124 report slots are recycled by spinning on the oldest: each slot holds the fence of the batch
that writes it, and in modes 0 and 2 that batch is submitted before the spin. A context that goes
away waits for its last fence, so no slot outlives its batch. What changes for a frame that waits
for a result ([BananaBread](../../gamedb/games/bananabread/)'s water): the wait starts at the check instead of the query's end when
nothing submitted the batch in between, which mode 2 makes rare.

No host test for these two: they change when batches go to the GPU, not what is in them; the A/B
shows it.

## History of the reference page

Moved here unchanged from docs/HOTPATHS.md, which now describes the current state only.

- 2026-10-18 early morning: the profiling batch, its PS3-side text files found broken, the analysis
  moved to the PC; 0033 and 0034 written (Mesa ps3.407).
- 2026-10-18 06:47 (row 57, commit da8239c): 0033 +53% on [BananaBread](../../gamedb/games/bananabread/), made the default in ps3.408.
  07:43 (row 58, commit 350683b): [QuakeSpasm](../../gamedb/games/quakespasm/) LUT and the fence pool neutral.
- 2026-10-18 morning: the second round (0035, 0036, cube2 0010, xmoto 0004, `shadow_fast`; Mesa
  ps3.416~dev, ps3rsx 0.250~dev). 14:21 and 14:38 (rows 64-65, commits 31e356a, 0382e3e): the query
  wait's single-run gain not confirmed.
- 2026-10-18 evening, batch 16 (row 68, commit 296f99d): chunks1 and stream repeated.
- 2026-10-19 (batch ssdroot2, rows 73 and 75): gameplay profiles of seven games on the SSD root
  (unsymbolised Mesa) and the `shadow_fast` A/B (no gain).
- 2026-10-19 afternoon: those seven profiles symbolised on the PC; the third round, Mesa 0041-0044
  (ps3.545~dev), built with host tests, waiting for batch hotpaths3.

