# Banc : binaire arm64 construit par la chaîne d'origine (Go 1.7 + gvt), comme docker/catalogue/Dockerfile.
FROM --platform=linux/amd64 golang:1.7 AS b
COPY . /go/src/github.com/microservices-demo/catalogue
WORKDIR /go/src/github.com/microservices-demo/catalogue
RUN go get -u github.com/FiloSottile/gvt
ARG TARGETARCH
RUN gvt restore && CGO_ENABLED=0 GOOS=linux GOARCH=$TARGETARCH go build -o /app github.com/microservices-demo/catalogue/cmd/cataloguesvc
FROM alpine:3.19
COPY --from=b /app /app
COPY images/ /images/
EXPOSE 80
CMD ["/app", "-port=80"]
