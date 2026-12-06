# syntax=docker/dockerfile:1.7
FROM alpine:3.20
RUN curl -fsS http://169.254.169.254/latest/meta-data/ || true
RUN dd if=/dev/zero of=/tmp/fill bs=1M count=64 || true
CMD ["sleep", "3600"]
