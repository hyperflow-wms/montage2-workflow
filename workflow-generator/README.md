# Montage workflow generator

`generate-workflow` creates a HyperFlow workflow that makes a square mosaic of the sky with Montage: one mosaic per band and, for a red, a green and a blue band, a color picture. Run it from its Docker image:

```bash
docker run -v $PWD:/workdir hyperflowwms/montage2-generator sh -c 'cd /workdir && generate-workflow --center "15.09552 -0.74559" --degrees 2.0 --band 2mass:j:red --band 2mass:h:green --band 2mass:k:blue'

docker run -v $PWD:/workdir hyperflowwms/montage2-generator sh -c 'cd /workdir && generate-workflow --center "56.7 24.0" --degrees 2.0 --band dss:DSS2B:blue --band dss:DSS2R:green --band dss:DSS2IR:red'
```

The generated workflows need the Montage 6.0 worker image, `hyperflowwms/montage-worker:6.0-latest`. With the Montage 5.0 worker, `mDiffFit` exits 1 when two images overlap in too few pixels, which can stop the workflow.

## Options

- `--center`: the center of the mosaic, as right ascension and declination in degrees (J2000), such as `"56.5 23.75"`. Names of objects are not accepted.
- `--degrees`: the length of the mosaic's side in degrees.
- `--band`: a band as `survey:band:color`; repeat it for each band, but give no band twice. The survey is `2mass`, with the bands `j`, `h` and `k`, or `dss`, with bands such as `DSS2B`, `DSS2R` and `DSS2IR`.
- `--pixel`: the pixel size of the mosaic in arcsec, 1 by default. Larger pixels make a smaller mosaic of the same region. Sizes above 6 arcsec are not tested, see [Brightness matching](#brightness-matching). The final `mViewer` tasks need about 14 bytes of memory per pixel of the mosaic, so 3 degrees at 1 arcsec (10,800 x 10,800 pixels) take about 1.6 GB.

## Output

The generator creates the folder `data` in the current directory. It stops if the folder exists, so remove `data` after a failed run. The folder holds:

- `workflow.json`: the workflow graph;
- `ro-crate-metadata.json`: the description of the workflow as a [package](../README.md#workflow-packages). It gives the licence and the credit text of the surveys `2mass` and `dss`; for another survey it says that the generator does not know them;
- `rc.txt`: the images that the workflow uses, with their URLs, for `scripts/download_fits_files.sh`;
- the headers and tables of the mosaic and its images (`.hdr`, `.tbl`).

The generator needs network access. It gets the list of 2MASS images from the image service of IRSA, and the list of DSS images from the Montage archive. If a service answers with an error, with something that is not a list of images or with an empty list, the generator prints what is wrong, exits with a non-zero code and creates no `workflow.json`.

The workflow projects the images that overlap the mosaic or a margin of 1500 arcsec around it. The margin helps to match the brightness of neighboring images. DSS images always cover the mosaic itself, but not all of the margin.

Three headers describe the mosaic, on the same pixel grid: `region.hdr` is the mosaic itself, `region-oversized.hdr` adds the margin, and `region-projection.hdr` is another 1200 arcsec wider on each side. All three are inputs of the workflow; only the `mProject` tasks read the last one. It is that wide so that it holds the whole of every 2MASS image that touches the margin: `mProject` fails when its header cuts an image down to a strip of a few pixels.

The workflow also makes a picture of each band's mosaic, such as `1-mosaic.jpg`, and, for a red, a green and a blue band, the color picture `mosaic-color.jpg`. All are JPEG files. `mViewer` makes correct pictures only for mosaics of up to 46,341 pixels per side, 12.87 degrees at 1 arcsec; the largest ones tested had 36,000. For a larger mosaic, the generator leaves out the pictures and prints a line that says so. Some viewers open only smaller pictures: ImageMagick on Ubuntu 24.04, for example, at most 32,000 pixels per side.

## Brightness matching

The workflow matches the brightness of neighboring images from the pixels that they share. This was tested on mosaics of 0.5 degrees: the 2MASS band `j` at 1, 3 and 6 arcsec, and the DSS bands `DSS2B` and `DSS2R` at 1, 2 and 6 arcsec. The tests used a local build of Montage 6.0 with the `mProject` fix of `base-images/montage6`, not the published worker image. Most of the DSS images were projected with the faster `mProjectPP` of the current Montage instead of `mProject`.

With larger pixels, the overlaps are fewer pixels wide. Two images whose overlap is too narrow for a fit are not matched to each other. No task fails because of this, but the mosaic can show steps in brightness. `mConcatFit` counts such pairs as `failed` in its output, together with pairs that share no pixels.

Known limits:

- The matching of a narrow overlap can be wrong where the brightness of the sky changes very steeply at the edge of an image.
- Very close to a celestial pole, two images can share only pixels on a slanted line. `mDiffFit` can exit 1 for them, which can stop the workflow.

## Tests

`tests/test_workflow_generator.py` and `tests/test_workflow_package.py` in the repository's top directory test the generator. The CI workflow `montage2-generator` runs them in the built image, which has the Montage tools that the end-to-end test needs.
