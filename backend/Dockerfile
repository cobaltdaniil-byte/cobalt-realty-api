FROM golang:1.27.5-alpine AS build
WORKDIR /src
COPY go.mod ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 GOOS=linux go build -trimpath -ldflags="-s -w" -o /out/cobalt-realty-api ./cmd/api
FROM gcr.io/distroless/static-debian13:nonroot
COPY --from=build /out/cobalt-realty-api /cobalt-realty-api
EXPOSE 8080
ENTRYPOINT ["/cobalt-realty-api"]
