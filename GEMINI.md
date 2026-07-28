# katareayush skills

Two skills ship with this extension. Load a skill's `SKILL.md` only when its trigger fires —
they are written to be read on demand, not up front.

- **`skills/video-captions/SKILL.md`** — burn accurately-timed captions into a video by
  transcribing its speech locally. Triggers: "add captions", "add subtitles", "caption this
  video", or any description of a caption look. Also `/captions`.
- **`skills/seedgen/SKILL.md`** — generate a runnable, schema-aware test-data seed script
  from the repo's real data model. Triggers: "seed the database", "generate test data",
  "create fixtures". Also `/seed`.

Inside those files, `${extensionPath}` expands to this extension's directory — use it to
resolve bundled scripts, since the working directory is the user's project.
