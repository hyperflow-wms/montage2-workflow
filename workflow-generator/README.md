# Montage workflow generator

`generate-workflow` creates a HyperFlow workflow that makes a square mosaic of the sky with Montage: one mosaic per band and, for a red, a green and a blue band, a color picture. Run it from its Docker image:

```bash
docker run -v $PWD:/workdir hyperflowwms/montage2-generator sh -c 'cd /workdir && generate-workflow --center "15.09552 -0.74559" --degrees 2.0 --band 2mass:j:red --band 2mass:h:green --band 2mass:k:blue'

docker run -v $PWD:/workdir hyperflowwms/montage2-generator sh -c 'cd /workdir && generate-workflow --center "56.7 24.0" --degrees 2.0 --band dss:DSS2B:blue --band dss:DSS2R:green --band dss:DSS2IR:red'
```

## Options

- `--center`: the center of the mosaic, as right ascension and declination in degrees (J2000), such as `"56.5 23.75"`. Names of objects are not accepted.
- `--degrees`: the length of the mosaic's side in degrees.
- `--band`: a band as `survey:band:color`; repeat it for each band. The survey is `2mass`, with the bands `j`, `h` and `k`, or `dss`, with bands such as `DSS2B`, `DSS2R` and `DSS2IR`.
- `--pixel`: the pixel size of the mosaic in arcsec, 1 by default. Larger pixels make a smaller mosaic of the same region. The final `mViewer` tasks need about 20 bytes of memory per pixel of the mosaic, so 3 degrees at 1 arcsec (10,800 x 10,800 pixels) take about 2.3 GB.

## Output

The generator creates the folder `data` in the current directory. It stops if the folder exists, so remove `data` after a failed run. The folder holds:

- `workflow.json`: the workflow graph;
- `rc.txt`: the images that the workflow uses, with their URLs, for `scripts/download_fits_files.sh`;
- the headers and tables of the mosaic and its images (`.hdr`, `.tbl`).

The generator needs network access. It gets the list of 2MASS images from the image service of IRSA, and the list of DSS images from the Montage archive. If a service answers with an error, with something that is not a list of images or with an empty list, the generator prints what is wrong, exits with a non-zero code and creates no `workflow.json`.

The workflow projects the images that overlap the mosaic or a margin of 1500 arcsec around it. The margin helps to match the brightness of neighboring images. DSS images always cover the mosaic itself, but not all of the margin.

## Tests

`tests/test_workflow_generator.py` in the repository's top directory tests the generator. The CI workflow `montage2-generator` runs it in the built image, which has the Montage tools that the end-to-end test needs.
