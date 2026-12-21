FROM golang:1.27.5-alpine AS build
WORKDIR /src
COPY go.mod ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 GOOS=linux go build -trimpath -ldflags="-s -w" -o /out/cobalt-realty-api ./cmd/api
RUN CGO_ENABLED=0 GOOS=linux go build -trimpath -ldflags="-s -w" -o /out/cobalt-realty-worker ./cmd/worker
FROM gcr.io/distroless/static-debian13:nonroot
COPY --from=build /out/cobalt-realty-api /cobalt-realty-api
COPY --from=build /out/cobalt-realty-worker /cobalt-realty-worker
EXPOSE 8080
ENTRYPOINT ["/cobalt-realty-api"]
