FROM golang:1.21-alpine AS builder
WORKDIR /src
RUN apk add --no-cache git
RUN git clone https://github.com/mhale/mailrouter.git .
RUN go mod tidy && go build -o /mailrouter .

FROM alpine:latest
WORKDIR /app
COPY --from=builder /mailrouter /app/mailrouter
EXPOSE 8080 2525
ENTRYPOINT ["/app/mailrouter", "-http=:8080", "-smtp=:2525", "-conf=/app/mailrouter.conf"]