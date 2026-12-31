# Default must equal .nvmrc (CI checks it); CI also passes it from .nvmrc.
ARG NODE_VERSION=24.23.0
FROM node:${NODE_VERSION}-bookworm

# These environment variables can be overwritten at run-time
ENV DJANGO_HOST=web
ENV DJANGO_PORT=80
ENV NODEJS_PORT=3000
ENV DEBUG=false

RUN npm install forever -g

RUN mkdir -p /app/log \
 && mkdir -p /app/log/forever \
 && touch /app/log/forever/forever.log

ARG TYPE=build-prod

WORKDIR /app/

COPY package*.json /app/
RUN npm install --unsafe-perm

COPY ./node /app/node
COPY ./static/js /app/static/js
RUN npm run $TYPE

COPY . /app/
EXPOSE 3000

# JSON form of the same shell command (the shell form already ran it through /bin/sh -c): clears JSONArgsRecommended.
CMD ["/bin/sh", "-c", "forever start -a -p ./ -l log/forever/forever.log -o log/forever/out.log -e log/forever/err.log static/bundles/server/server-bundle.js && tail -f log/forever/forever.log"]
