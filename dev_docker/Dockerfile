ARG NODE_VERSION=24.23.0
FROM node:${NODE_VERSION}-bookworm-slim AS node

FROM python:3.9-slim
ARG NODE_VERSION

# Set the working directory to /app
WORKDIR /app

# Copy the current directory contents into the container at /app
COPY . /app

# Install dependencies
RUN apt-get update && apt-get install -y \
    libpq-dev \
    gcc \
    git \
    && apt-get update && apt-get install -y curl

# The pinned Node (see .nvmrc)
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -sf ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -sf ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx
RUN test "$(node --version)" = "v${NODE_VERSION}" && test "$(command -v node)" = /usr/local/bin/node && npm --version

# Install any needed packages specified in requirements.txt
RUN pip install --trusted-host pypi.python.org -r requirements.txt

# Make port 8000 available to the world outside this container
EXPOSE 8000

# Command to run the application
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]