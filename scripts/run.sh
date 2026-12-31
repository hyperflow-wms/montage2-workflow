#!/bin/bash
# Runs the workflow in data/ on this machine. The engine, Redis and every task
# run in Docker containers. Start it in the folder that holds data/.

set -e

data=$PWD/data
if [ ! -f "$data/workflow.json" ] ; then
	echo "No such file: $data/workflow.json. Generate a workflow first, and run this script in the folder that holds data/." >&2
	exit 1
fi

# The engine starts the tasks in the network of this name
network=hyperflow-net
# A name for each folder: it lets the next run remove the Redis of a killed one
redis=hyperflow-redis-$(cksum <<< "$data" | cut -d ' ' -f 1)
# The tasks run as the owner of data/, so that they can write there
read -r _ _ uid gid _ < <(ls -ldn "$data/")

# Removes Redis and the containers that mount data/, which are the engine and the
# tasks. Docker keeps finished tasks until then. The network stays while other
# running containers use it.
cleanup() {
	docker rm -fv "$redis" $(docker ps -aq --filter network="$network" --filter volume="$data") || true
	docker network rm "$network" || true
} > /dev/null 2>&1

# A killed run leaves its containers, and its tasks would still write to data/
cleanup
trap cleanup EXIT

docker network inspect "$network" > /dev/null 2>&1 || docker network create "$network" > /dev/null
docker run -d --rm --name "$redis" --network "$network" redis:7-alpine > /dev/null
# The engine ends with an error if Redis does not answer yet
docker exec "$redis" sh -c 'until redis-cli ping > /dev/null 2>&1; do sleep 0.2; done'

# With --init, Ctrl-C stops the engine. The engine puts HF_VAR_WORK_DIR into a
# shell command, so the path is quoted for a shell.
docker run --rm --init --network "$network" \
	-v /var/run/docker.sock:/var/run/docker.sock \
	-v "$data:/wfdir" \
	-e REDIS_URL="redis://$redis:6379" \
	-e HF_VAR_HFLOW_IN_CONTAINER=true \
	-e HF_VAR_function=redisCommand \
	-e HF_VAR_WORKER_CONTAINER=hyperflowwms/montage-worker:6.0-latest \
	-e HF_VAR_WORK_DIR="$(printf %q "$data")" \
	-e USER_ID="$uid" -e USER_GID="$gid" \
	hyperflowwms/hyperflow hflow run /wfdir
