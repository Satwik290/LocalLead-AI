FROM node:24-slim
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Next fixes the forwarding address at build time.
ARG API_URL=http://api:8000
RUN API_URL=$API_URL npm run build
USER node
CMD ["npm", "start"]
