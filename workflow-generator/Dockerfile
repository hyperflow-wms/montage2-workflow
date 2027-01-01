FROM hyperflowwms/montage-base:6.0-node20

LABEL maintainer "Bartosz Balis <balis@agh.edu.pl>"

RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 python3-astropy && \
    rm -rf /var/lib/apt/lists/* && \
    npm install -g @hyperflow/pegasus-convert@0.3.0

WORKDIR /montage-workflow-v2
COPY . .

ENV PATH /montage-workflow-v2:$PATH
ENV PYTHONPATH=/montage-workflow-v2

# the version of this image, for the descriptions that describe-workflow.py writes
ARG VERSION
ENV GENERATOR_VERSION=$VERSION
