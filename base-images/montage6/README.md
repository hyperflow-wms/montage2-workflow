# Montage 6.0 Base Image

This base image contains the Montage 6.0 toolkit with Node.js 20 LTS. The
worker image (`worker-images/montage6-worker`) builds on it.

## GCC compatibility patch

Montage 6.0 defines some globals in several translation units and relies on
the linker merging them. gcc 10 and later default to `-fno-common`, so those
modules fail to link with "multiple definition" errors. `changes.patch` adds
`-fcommon` to the 44 Makefiles that need it. They cover the top-level
`Montage/Makefile.LINUX`, the affected `MontageLib` modules, `lib/src/coord`,
and the `util` tools.

## mDiffFit patch

`changes.patch` also changes `mDiffFit` (`grid/Pegasus/mDiffFit.c`) to exit 0
when `mFitplane` reports "Too few pixels to fit". This happens when two images
overlap in a strip only one pixel wide or high, which can occur in any large
mosaic. The HyperFlow charts stop a workflow at its first failed task, so a
non-zero exit code would end the run. The status file still says
`stat="ERROR"`, and `mConcatFit` leaves such a pair out of its fit table. Every
other `mFitplane` error makes `mDiffFit` exit 1.

## mProject patch

`changes.patch` also sets the flag `haveTop` to 0 before `mProject`
(`MontageLib/Project/montageProject.c`) goes through the rows of the input
image. Neighboring rows of pixels share their corners, and the flag says
whether the corners of the previous row can be used again. The first row has
no previous row, but Montage 6.0 reads the flag there without having set it.
Without this line, the first row can get its corners from memory that nothing
has filled, with these effects in tests with a local build:

- The first row of the input image is missing in the output.
- With output pixels of more than 1 arcsec, some pixels got an area that is
  far too large. `mDiff` drops every pixel whose combined area differs by more
  than a third from the sum of the two images' mean areas, so one such area can
  make it drop the whole overlap. `mDiffFit` then writes "All pixels are
  blank" and exits 0, and the brightness of the two images is not matched. In a
  0.5 degree mosaic of the 2MASS band J at 6 arcsec, 46 of 272 overlaps were
  lost in this way.
- Near a celestial pole, `mProject` can take very long: 1,074 s for one 2MASS
  image at declination 88, and 38 s with the line.

The line does not make the background matching reliable above 1 arcsec. `mDiff`
also keeps pixels at the edge of an overlap that an image covers only in part,
and these give a wrong slope when the overlap is only a few pixels wide. In the
mosaic above, with the line, 271 of the 272 overlaps get a fit, but 28 of these
fits are wrong: the brightness of the images still has a standard deviation of
6.8 counts after the correction, against 9.4 before it. `mProject` can also
still give a pixel a far too large area for a reason other than the flag; at 2
arcsec, this happened to two pixels in one of the 90 images.

## Tool check

Montage's build does not stop when a module fails. `MontageLib/Makefile` runs
each module with a leading `-`. The top-level `Makefile` and `grid/Makefile`
run `(cd X; make; make install)`, where only the last command's status counts.
A build with a missing patch therefore exits 0 and produces an image without
tools such as `mViewer`.

`check-tools.sh` lists every Montage tool the workflow runs and fails if any
of them is not on `PATH`. The Dockerfile runs it after installing Montage, so
an incomplete build fails. The worker CI runs the same script against the
finished worker image, which catches a broken base published by other means.

## Image tags

- `hyperflowwms/montage-base:6.0-node20` - full version tag
- `hyperflowwms/montage-base:6.0-latest` - latest build for Montage 6.0

## Building

The GitHub Actions workflow `.github/workflows/montage6-base.yml` builds the
image for every change to this directory and pushes it when the change lands
on master. A successful push on master triggers a rebuild and push of the
Montage 6 worker, so the published worker is built on the published base.

A manual run of the base workflow with `push` enabled does not trigger the
worker. Run the `montage6-worker` workflow manually with `push` enabled
afterwards.

To build locally:

```bash
make image  # Build locally (always --no-cache)
make push   # Build and push to Docker Hub
```
