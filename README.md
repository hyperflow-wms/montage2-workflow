# Pegasus Montage v2 workflow for HyperFlow

This is a port of Pegasus [Montage 2 workflow](https://github.com/pegasus-isi/montage-workflow-v2) to HyperFlow.

## Repository Structure

This repository builds Docker images for running Montage workflows with the HyperFlow workflow engine. It supports both Montage 5.0 and 6.0 with a clean hierarchical structure:

```
montage2-workflow/
├── base-images/              # Base images with Montage + Node.js
│   ├── montage5/            # Montage 5.0 + Node 12
│   └── montage6/            # Montage 6.0 + Node 20
├── worker-images/           # Worker images with HyperFlow executor
│   ├── montage5-worker/    # Montage 5.0 worker
│   └── montage6-worker/    # Montage 6.0 worker
├── workflow-generator/      # Workflow generation tools
├── workflows/               # Ready-made workflow packages
├── data-container/         # Data container configuration
├── scripts/                # Utility scripts
└── tests/                  # Tests
```

## Docker Images and Tagging Schema

### Base Images
Base images contain Montage toolkit and Node.js runtime:

- **Montage 5.0**: `hyperflowwms/montage-base:5.0-node12`
  - Also tagged as: `hyperflowwms/montage-base:5.0-latest`

- **Montage 6.0**: `hyperflowwms/montage-base:6.0-node20`
  - Also tagged as: `hyperflowwms/montage-base:6.0-latest`

### Worker Images
Worker images add HyperFlow job executor to base images:

- **Montage 5.0 Worker**: `hyperflowwms/montage-worker:5.0-je1.3.4`
  - Also tagged as: `hyperflowwms/montage-worker:5.0-latest`

- **Montage 6.0 Worker**: `hyperflowwms/montage-worker:6.0-je1.3.4`
  - Also tagged as: `hyperflowwms/montage-worker:6.0-latest`

Tag format: `<montage-version>-je<executor-version>`

## Building Images

### Build all images
```bash
make build-all
```

### Build specific images
```bash
make build-base-5      # Build Montage 5.0 base image
make build-base-6      # Build Montage 6.0 base image
make build-worker-5    # Build Montage 5.0 worker image
make build-worker-6    # Build Montage 6.0 worker image
```

### Push to Docker Hub
```bash
make push-all          # Build and push all images
make push-worker-6     # Build and push only Montage 6.0 worker
```

### Help
```bash
make help              # Show all available targets
```

## Generate Example Workflows

Two scripts are provided to generate example workflows:
- `scripts/genwf-2mass.sh` (4456 tasks)
- `scripts/genwf-dss.sh` (382 tasks)

The scripts invoke Docker images and create the subdirectory `data` in the current directory. It holds the HyperFlow workflow graph (`workflow.json`) and the workflow's index files, but no `fits` image files.

You can also directly use the `hyperflowwms/montage2-generator` image to generate other workflows, see the scripts for command examples. For example, to generate smaller workflows, use a smaller value of the `--degrees` parameter.

## Download `fits` data

The bulk of workflow input data are images in the `fits` format which can be downloaded after the workflow has been generated:

```bash
(cd data && sudo ../scripts/download_fits_files.sh rc.txt)
```

(sudo may be necessary due to root/root ownership of the `data` subfolder)

The script saves the images in the current directory. It goes through the whole list even when some downloads fail. A download fails when the server answers with an error or with something that is not a complete FITS file, such as an HTML page or a file that was cut short. The script checks that the file starts as FITS, that a gzip file is intact, and that the unpacked size is a whole number of FITS blocks (2880 bytes). The script prints the names of all failed files at the end and exits with a non-zero code. It saves nothing from a failed download, and never deletes a file that is already there under the image's name.

You can run the script again: it keeps the valid files and downloads those that are missing or invalid. An invalid file stays in place, and is reported on every run, until a valid download replaces it.

## Workflow packages

A workflow package is a folder with everything that a workflow needs to run, except for the images:

- `workflow.json`, the workflow graph;
- the tables and headers that its tasks read;
- `ro-crate-metadata.json`, the description of the package in the [RO-Crate](https://www.researchobject.org/ro-crate/) format. It names the command and the image that made the workflow, the worker image, and the licence and the credit text of the survey. It lists the input files, and each image with its web address.

Every `data` folder that the generator makes is a package. So you can generate a workflow on a laptop, without its images, and run it on a cluster. Copy the folder there:

```bash
scp -r data <user>@<cluster>:<folder>
```

Use a new `<folder>`, which does not exist yet, for each package. `scp` copies into a folder that exists, as `<folder>/data`. DSS images have the same names in every workflow, so in a folder with the images of another package, the old images would stay.

Then fetch the images into the copy, on the cluster:

- `scripts/download_fits_files.sh`, as shown above, reads their addresses from `rc.txt` in the same folder.
- `hflow fetch <folder>` reads the description. For a folder that holds a package, it needs a HyperFlow version newer than 1.13.0.

### Ready-made packages

The folder `workflows` has three packages, all with three bands:

| Package | Mosaic | Tasks | Images | Disk space for a run |
|---|---|---|---|---|
| `m51-dss-0.25deg` | the galaxy M51, 0.25 degrees wide, 2 arcsec per pixel, DSS | 58 | 12 (76 MB) | 0.8 GB |
| `rho-oph-2mass-0.1deg` | the Rho Ophiuchi region, 0.1 degrees wide, 1 arcsec per pixel, 2MASS | 757 | 150 (220 MB) | 2.9 GB |
| `rho-oph-2mass-10deg` | the same region, 10 degrees wide, 1 arcsec per pixel, 2MASS | 60,064 | 11,862 (17.7 GB) | 315 GB |

Get one with its images into a new folder:

```bash
hflow fetch "https://raw.githubusercontent.com/hyperflow-wms/montage2-workflow/<commit>/workflows/<name>" <folder>
```

`<commit>` is a commit or a tag of this repository that has the package. The command needs a HyperFlow version newer than 1.13.0. It can also run with Docker, see the [README of HyperFlow](https://github.com/hyperflow-wms/hyperflow#readme).

To run the workflow on one machine, fetch the package into a new folder `data` at the top of a checkout of this repository. Then start `./scripts/run.sh` there, as in [Running on a Single Machine](#running-on-a-single-machine). The script uses the worker image `hyperflowwms/montage-worker:6.0-latest`. The description names the exact image that the package was made for, `6.0-je1.4.3` with its digest.

The description also has the credit text for the images, and what their archive says about a licence. The DSS images may not be used commercially.

The workflow of M51 has run completely on one machine. The two of Rho Ophiuchi have not run yet as they are here. They ran on one node of a cluster as an earlier version of the generator made them, with the same images and tasks, but without the option `-n` of `mDiffFit` and with PNG pictures. The 10-degree run made its mosaics in 96 minutes on 48 cores. The mosaic of the band `h` has steps in its background: up to 26 counts on a sky of 405, and up to 53 next to the star Antares. The four picture tasks failed, and were repeated with JPEG.

### Prepare a ready-made package

A ready-made package is for other people to run. Its images also have a copy in S3, at `https://s3p.cloud.cyfronet.pl/hyperflow-datasets/montage/<name>/`, where `<name>` is the name of the package folder. `scripts/add-image-copy.py` adds the addresses of this copy and the checksums of the files to the description. It does not copy the images.

Use each package name only once, and do not change its images in S3 afterwards, because the name is part of their addresses.

1. Copy `workflow.json`, `ro-crate-metadata.json` and the tables and headers that the description lists into a folder with the name of the package. Leave out the other files of `data`: `rc.txt` and `tc.txt` hold paths of your machine.
2. Make these changes in the folder:
   - In the description, replace the tag `6.0-latest` of the worker image with the tag of a version and its digest, in the form `6.0-je1.4.3@sha256:<digest>`. `docker pull` prints the digest. A tag alone can get a new image, so only the digest makes sure that the package keeps its worker.
   - For DSS images, replace the last part of the DSS paragraph in the credit text, from "The copyright holders and the further texts" to the end of that paragraph, with the texts for the plates that the images come from. They are on the two pages that it names. The credit of another survey, such as 2MASS, is a paragraph of its own and stays. The header of each image names its survey and copyright holder.
   - If `workflow.json` is larger than 50 MB, write it without indentation, with `python3 -m json.tool --compact workflow.json new.json`, and rename `new.json` to `workflow.json`. GitHub warns about files above 50 MB and refuses those above 100 MB.
3. Run `sha256sum *.fits > sums.txt` in the folder with the images, as they were downloaded. They can be on another machine.
4. Run `scripts/add-image-copy.py <package folder> sums.txt`.

Each image then has two addresses, first the copy and then the original one. DSS images get no checksum, because the DSS archive writes the date of the request into each file. If a file or a checksum is missing, the script names it and leaves the description as it was. Run the script again after you change a file in the package.

## Running Workflows

The worker containers are provided to run workflows in a distributed infrastructure, e.g. using the [HyperFlow Kubernetes deployment](https://github.com/hyperflow-wms/hyperflow-k8s-deployment).

### Choose Your Montage Version

Specify which worker image to use based on your requirements:
- Montage 5.0: `hyperflowwms/montage-worker:5.0-latest`
- Montage 6.0: `hyperflowwms/montage-worker:6.0-latest`

Workflows made with the generator of this repository need the Montage 6.0 worker. With the Montage 5.0 worker, `mDiffFit` exits 1 when two images overlap in too few pixels, which can stop the workflow.

### Running on a Single Machine

`scripts/run.sh` runs the workflow in the folder `data` on one Linux machine (amd64). The HyperFlow engine, Redis and every task run in containers. The machine needs `bash`, `flock` (util-linux), Docker with its daemon at `/var/run/docker.sock`, and `wget` and `gzip` for the download. Rootless Docker and Docker Desktop have not been tried.

These commands generate and run a small workflow that makes pictures of the galaxy M51 from three DSS bands. Run them in the top directory of the repository. The folder `data` must not exist yet: remove it if it is left from another workflow or from a generator run that failed. `docker pull` replaces older images on the machine; the script itself pulls the engine.

```bash
docker pull hyperflowwms/montage2-generator
docker pull hyperflowwms/montage-worker:6.0-latest
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/workdir" hyperflowwms/montage2-generator sh -c 'cd /workdir && generate-workflow --center "202.47 47.2" --degrees 0.25 --pixel 2 --band dss:DSS2B:blue --band dss:DSS2R:green --band dss:DSS2IR:red'
(cd data && ../scripts/download_fits_files.sh) && ./scripts/run.sh
```

The image archive often answers with an error. The workflow then does not start. Run the last line again until all images are there: it downloads only the missing ones.

The workflow has 58 tasks and uses 12 images, 76 MB in all. After the run, `data` takes about 0.8 GB. In a test without containers, with four tasks at a time, the workflow took 18 minutes. The engine runs up to ten tasks at a time.

The results are in `data`: a mosaic and a picture for each band, `1-mosaic.fits` and `1-mosaic.jpg` to `3-mosaic.fits` and `3-mosaic.jpg`, and the color picture `mosaic-color.jpg`.

The script prints a line when a task starts and when it ends. A failed task shows as `failed:` with its exit code. The engine then goes on, and the script still exits with 0. The logs of the tasks are in `data/logs-hf`. When Docker cannot start a task's container, the script prints Docker's error and waits without end: stop it with Ctrl-C.

Ctrl-C stops the workflow; the script then needs a few seconds to remove its containers. The next run starts the workflow from the beginning. The script does not start while another run or any container uses `data`. If a run was killed, the message gives the command that removes its running containers. Do this again if the next start still finds some: the old engine starts tasks until it is gone. The finished tasks of a killed run stay; `docker container prune` removes them, with all other stopped containers on the machine.

The network `hyperflow-net` stays after a run. Docker Compose, as in the tests of `1000genome-workflow`, can only create a network of that name after `docker network rm hyperflow-net`.

## Montage Version Notes

### Montage 5.0
- Based on Alpine Linux with Node.js 12
- Includes patches for handling no-overlap cases in mProject and mDiffFit
- See [base-images/montage5/patches.diff](base-images/montage5/patches.diff) for details

### Montage 6.0
- Based on Debian Bookworm with Node.js 20 LTS
- Includes GCC 10+ compatibility patches (`-fcommon` flag)
- See [base-images/montage6/README.md](base-images/montage6/README.md) for details

## Tests

The tests need Python 3.9 or later, `bash`, `wget` and `gzip`, and no network access. Run them in the top directory of the repository:

```bash
python3 -m unittest discover -s tests
```

## Compile Montage to run on AWS Lambda

In order to run this workflow on AWS Lambda one has to compile and statically link montage.

Download montage:
```bash
wget http://montage.ipac.caltech.edu/download/Montage_v5.0.tar.gz
```

Extract the files.

In order to statically link needed executables we have to go to folders that are building following tasks:
```
mImgtbl
mBackground
mAdd
mDiffFit
mConcatFit
mBgModel
mProject
mDiff
mFitplane
```

Example for mAdd:

1. Go to `<montage folder>/MontageLib/Add`
2. Open `Makefile.LINUX`
3. Add `-static -static-libgcc` to `LIBS` variable

Do it for every executable. `make` project. Check with command `ldd` if program was correctly linked. You should see something like this:
```bash
ldd mAdd
# output:
# is not dynamic executable
```

Unfortunately there is a problem with `mViewer`. For some reason it cannot be statically linked against freetype library. Fortunately there is a solution to this problem.

Run docker with Amazon Linux 2 (this is the same image that is ran on AWS Lambda). Login into docker. Download or copy Montage. Try to make. Install missing packages. When successfully compiled execute:
```bash
ldd mViewer
# Output:
# libfreetype.so.6 => /usr/lib/x86_64-linux-gnu/libfreetype.so.6
# <some other standard libraries>
```

Extract `libfreetype.so.6` as well as file that `libfreetype.so.6` is pointing to (at the time of writing this tutorial it was `libfreetype.so.6.10.0`)

All these files should be present while deploying AWS Lambda executor. If for some reason you do not want to statically link, you can run Amazon Linux 2 image and build executables there (libfreetype.so.6 still has to be copied from image and present in AWS Lambda execution package)
