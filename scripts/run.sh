#!/bin/bash
# Runs the workflow in data/ on this machine. The engine, Redis and every task
# run in Docker containers. Start it in the folder that holds data/.
set -e

if [ ! -f data/workflow.json ] ; then
	echo "No such file: $PWD/data/workflow.json. Generate a workflow first, and run this script in the folder that holds data/." >&2
	exit 1
fi
data=$(cd ./data && pwd -P)
users=$(docker ps --filter volume="$data" --format '{{.Names}}' &&
	docker ps --filter label=hyperflow-data="$data" --format '{{.Names}}')
if [ -n "$users" ] ; then
	echo "Containers still use $data, for example those of another run, or of one that was killed. To stop and remove them:" >&2
	echo "docker rm -fv ${users//$'\n'/ }" >&2
	exit 1
fi

network=hyperflow-net   # the engine starts the tasks in the network of this name
worker=hyperflowwms/montage-worker:6.0-latest
run=hyperflow-$$-$RANDOM
# The engine starts tasks until it is gone, and Docker keeps the finished ones.
# So the engine is removed first, and the tasks are listed after that.
cleanup() {
	docker ps -aq --filter name="$run-" | xargs -r docker rm -fv > /dev/null
	docker ps -aq --filter network=$network --filter ancestor=$worker --filter volume="$data" |
		xargs -r docker rm -fv > /dev/null
}
trap 'cleanup || true' EXIT

# The second look accepts a network that another run has just created
docker network inspect $network > /dev/null 2>&1 || docker network create $network > /dev/null ||
	docker network inspect $network > /dev/null
docker run -d --rm --name "$run-redis" --label hyperflow-data="$data" --network $network redis:7-alpine > /dev/null
[ "$(docker ps -q --filter label=hyperflow-data="$data" | wc -l)" -eq 1 ] || { echo "Another run has just started in $data." >&2; exit 1; }
# The engine ends with an error if Redis does not answer yet
docker exec "$run-redis" sh -c 'until redis-cli ping > /dev/null 2>&1; do sleep 0.2; done'

# With --init, Ctrl-C stops the engine. An old engine image may lack the Docker
# client. The engine puts HF_VAR_WORK_DIR into a shell command, hence printf %q.
# The tasks run as the owner of data/, so that they can write there.
docker run --rm --init --pull always --name "$run-engine" --network $network \
	-v /var/run/docker.sock:/var/run/docker.sock -v "$data:/wfdir" \
	-e REDIS_URL="redis://$run-redis:6379" \
	-e HF_VAR_HFLOW_IN_CONTAINER=true -e HF_VAR_function=redisCommand \
	-e HF_VAR_WORKER_CONTAINER=$worker -e HF_VAR_WORK_DIR="$(printf %q "$data")" \
	-e USER_ID="$(stat -c %u "$data")" -e USER_GID="$(stat -c %g "$data")" \
	hyperflowwms/hyperflow hflow run /wfdir
