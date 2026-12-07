FROM golang:1.21-alpine AS builder
WORKDIR /src
RUN apk add --no-cache git
RUN git clone https://github.com/mhale/mailrouter.git .
RUN go mod init mailrouter
RUN go get github.com/mhale/smtpd
RUN go get github.com/streadway/simpleuuid
RUN go get github.com/jteeuwen/go-bindata
RUN sed -i 's/, mailHandler,/, mailHandlerAdapter,/' mailrouter.go
RUN printf '\n\nfunc mailHandlerAdapter(origin net.Addr, from string, to []string, data []byte) error {\n\tmailHandler(origin, from, to, data)\n\treturn nil\n}\n' >> mailrouter.go
RUN go build -o /mailrouter .

FROM alpine:latest
RUN apk add --no-cache ca-certificates
WORKDIR /app
COPY --from=builder /mailrouter /app/mailrouter
EXPOSE 8080 2525
ENTRYPOINT ["/app/mailrouter", "-http=:8080", "-smtp=:2525", "-conf=/app/mailrouter.conf"]