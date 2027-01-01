#!/bin/bash
# Runs the workflow in data/ on this machine. The engine, Redis and every task
# run in Docker containers. Start it in the folder that holds data/.
set -e

if [ ! -f data/workflow.json ] ; then
	echo "No such file: $PWD/data/workflow.json. Generate a workflow first, and run this script in the folder that holds data/." >&2
	exit 1
fi
data=$(cd ./data && pwd -P)
exec 9< "$data"   # for the lock, which ends with the script
flock -n 9 || { echo "Another run is using $data." >&2; exit 1; }

users=$(docker ps --filter volume="$data" --format '{{.Names}}' &&
	docker ps --filter label=hyperflow-data="$data" --format '{{.Names}}')
if [ -n "$users" ] ; then
	echo "Containers use $data. If a killed run left them, remove them and start again; leave out those that do not belong to a workflow:" >&2
	echo "docker rm -fv ${users//$'\n'/ }" >&2
	exit 1
fi

network=hyperflow-net   # the engine starts the tasks in the network of this name
run=hyperflow-$$-$RANDOM
# The engine starts tasks until it is gone, so it is removed before they are
# listed. The command of a task contains the address of its run's Redis.
cleanup() {
	docker ps -aq --filter name="$run-" | xargs -r docker rm -fv > /dev/null
	docker ps -a --no-trunc --format '{{.ID}} {{.Command}}' |
		awk -v redis="redis://$run-redis:" 'index($0, redis) { print $1 }' | xargs -r docker rm -fv > /dev/null
}
trap 'cleanup || true' EXIT

# The second look accepts a network that another run has just created
docker network inspect $network > /dev/null 2>&1 || docker network create $network > /dev/null ||
	docker network inspect $network > /dev/null
docker run -d --rm --name "$run-redis" --label hyperflow-data="$data" --network $network redis:7-alpine > /dev/null
# The engine ends with an error if Redis does not answer yet
docker exec "$run-redis" sh -c 'until redis-cli ping > /dev/null 2>&1; do sleep 0.2; done'

# --init lets Ctrl-C stop the engine. Old engine images lack the Docker client.
# HF_VAR_WORK_DIR becomes part of a shell command. The tasks run as the owner of
# data/, to write there. 9<&- frees the lock if docker outlives a killed script.
docker run --rm --init --pull always --name "$run-engine" --network $network \
	-v /var/run/docker.sock:/var/run/docker.sock -v "$data:/wfdir" \
	-e REDIS_URL="redis://$run-redis:6379" -e HF_VAR_HFLOW_IN_CONTAINER=true -e HF_VAR_function=redisCommand \
	-e HF_VAR_WORKER_CONTAINER=hyperflowwms/montage-worker:6.0-latest -e HF_VAR_WORK_DIR="$(printf %q "$data")" \
	-e USER_ID="$(stat -c %u "$data")" -e USER_GID="$(stat -c %g "$data")" \
	hyperflowwms/hyperflow hflow run /wfdir 9<&-
