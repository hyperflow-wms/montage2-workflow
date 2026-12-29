#!/bin/bash
# TODO: using mArchiveExec to download files returns 400 Bad Request, so wget is used

# is_fits needs the status of the last command in its pipelines
set +o pipefail

# Without this, bash can go on with the list after Ctrl-C. The script ends by
# the signal itself, so that a script that calls this one stops too.
part=
trap '[ -z "$part" ] || rm -f "$part"; trap - INT; kill -INT $$' INT

default="rc.txt"
file=${1:-rc.txt}
echo "$file"

if [ ! -r "$file" ] || [ -d "$file" ] ; then
	echo "Cannot read the list of files: $file" >&2
	exit 1
fi

# Succeeds if the file starts as FITS and consists of whole FITS blocks of 2880
# bytes, either plain or in an intact gzip file: with -f, gzip copies data that
# is not in gzip format unchanged.
is_fits() {
	gzip -cdf < "$1" > /dev/null &&
	gzip -cdf < "$1" | head -c 9 | grep -q '^SIMPLE  =' &&
	gzip -cdf < "$1" | wc -c | awk '{ exit $1 % 2880 != 0 }'
}

failed=()
while read -r name url _ || [ -n "$name" ] ; do
	url=${url#\"}
	url=${url%\"}
	# The generator lists its own tables and headers with a file:// URL
	if [ -z "$name" ] || [[ $url == file://* ]] ; then
		continue
	fi
	if [ -f "$name" ] && is_fits "$name" ; then
		continue
	fi
	echo "Downloading $name ..."
	# mktemp only picks an unused name: a file that it makes is private to the user
	part=$(mktemp -u "$name.part.XXXXXX")
	if ! { wget -O "$part" "$url" && is_fits "$part" && mv "$part" "$name"; } ; then
		[ -z "$part" ] || rm -f "$part"
		failed+=("$name")
	fi
done < "$file"

if [ ${#failed[@]} -gt 0 ] ; then
	echo "Not downloaded, or not a valid FITS file:" >&2
	printf '%s\n' "${failed[@]}" >&2
	exit 1
fi


#docker run -a stdout -a stderr --name montage2-fits-download -v $PWD:/workdir hyperflowwms/montage2-generator sh -c 'cd /workdir/data && mArchiveExec -d 1 1-images.tbl'
#docker run -a stdout -a stderr --name montage2-fits-download -v $PWD:/workdir hyperflowwms/montage2-generator sh -c 'cd /workdir/data && mArchiveExec -d 1 2-images.tbl'
#docker run -a stdout -a stderr --name montage2-fits-download -v $PWD:/workdir hyperflowwms/montage2-generator sh -c 'cd /workdir/data && mArchiveExec -d 1 3-images.tbl'
