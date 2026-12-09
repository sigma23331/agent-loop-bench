#!/bin/sh
set -eu
cd /app
go test -mod=readonly -run='^$' ./...
cd /app/plugins/beego
go test -mod=readonly -run='^$' ./.
cd /app/plugins/caddy
go test -mod=readonly -run='^$' ./.
cd /app/plugins/chi
go test -mod=readonly -run='^$' ./.
cd /app/plugins/dotweb
go test -mod=readonly -run='^$' ./.
cd /app/plugins/echo
go test -mod=readonly -run='^$' ./.
cd /app/plugins/fiber
go test -mod=readonly -run='^$' ./.
cd /app/plugins/gin
go test -mod=readonly -run='^$' ./.
cd /app/plugins/go-zero
go test -mod=readonly -run='^$' ./.
cd /app/plugins/goa
go test -mod=readonly -run='^$' ./.
cd /app/plugins/goyave
go test -mod=readonly -run='^$' ./.
cd /app/plugins/hertz
go test -mod=readonly -run='^$' ./.
cd /app/plugins/kratos
go test -mod=readonly -run='^$' ./.
cd /app/plugins/roadrunner
go test -mod=readonly -run='^$' ./.
cd /app/plugins/souin
go test -mod=readonly -run='^$' ./. ./providers
cd /app/plugins/webgo
go test -mod=readonly -run='^$' ./.
