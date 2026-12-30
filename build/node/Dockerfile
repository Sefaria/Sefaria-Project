FROM us-east1-docker.pkg.dev/production-deployment/containers/base-node:v22.0.0
ARG TYPE=build-prod

WORKDIR /app/

COPY package*.json /app/
RUN npm install --unsafe-perm

COPY ./node /app/node
COPY ./static/js /app/static/js
RUN npm run $TYPE

COPY . /app/

# Prototype sheets editor (sheets-next-poc). Started only where the chart sets sheetsNext.enabled.
RUN cd sheets-next-poc && npm ci --include=dev && npm run build && rm -rf node_modules

EXPOSE 3000

CMD forever start -a -p ./ -l log/forever/forever.log -o log/forever/out.log -e log/forever/err.log static/bundles/server/server-bundle.js && tail -f log/forever/forever.log
