ARG NODE_VERSION=24.23.0
FROM node:${NODE_VERSION}-bookworm
ARG NODE_VERSION

RUN test "$(node --version)" = "v${NODE_VERSION}"

WORKDIR /app

COPY package.json package-lock.json ./

RUN npm ci --include=dev

COPY . .

EXPOSE 6006

ENV NODE_ENV=development \
    STORYBOOK_PORT=6006 \
    STORYBOOK_HOST=0.0.0.0

CMD ["npm", "run", "storybook", "--", "--host", "0.0.0.0", "--port", "6006", "--no-open"]
