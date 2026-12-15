# Take an upstream docker image as an argument
# build the static directory there

# SRC_IMG will be the `web` container, with the assets collected in /app/static-collected. Every build passes it;
# the scratch default only keeps FROM valid (InvalidDefaultArgInFrom): without the argument the COPY below fails.
ARG SRC_IMG=scratch

FROM ${SRC_IMG} AS static_source

FROM opentracing/nginx-opentracing:nginx-1.23.3
RUN mkdir /app/
COPY --from=static_source /app/static-collected /app/static/
