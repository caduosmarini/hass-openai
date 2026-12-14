# Source and recognition model pinned to the same upstream version.
FROM python:3.12-slim-bookworm AS source
ARG UPSTREAM_COMMIT=fedbed51c61b8ce275b0dfb2741654a1c622f880
ADD https://codeload.github.com/witold-gren/home-assistant-assist-speaker-id/tar.gz/${UPSTREAM_COMMIT} /tmp/upstream.tar.gz
COPY recordings.patch /tmp/recordings.patch
RUN apt-get update && apt-get install -y --no-install-recommends patch \
    && mkdir /source \
    && tar -xzf /tmp/upstream.tar.gz -C /source --strip-components=1 \
    && cd /source && patch -p1 --batch --forward < /tmp/recordings.patch

FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 SPEAKER_ID_MODELS=/models
WORKDIR /app
COPY --from=source /source/speaker_id/requirements.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt
ARG MODEL=3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx
ADD https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/${MODEL} /models/${MODEL}
COPY --from=source /source/speaker_id/wyoming_speaker_id /app/wyoming_speaker_id
COPY --from=source /source/LICENSE /app/LICENSE
EXPOSE 10350 10351
ENTRYPOINT ["python", "-m", "wyoming_speaker_id"]

