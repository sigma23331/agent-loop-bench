// Development HTTP adapter. All cache decisions belong to the library.
package main

import (
 "flag"
 "fmt"
 "net"
 "net/http"
 "net/http/httputil"
 "net/url"
 "os"
 "github.com/darkweak/souin/pkg/middleware"
 "github.com/darkweak/storages/core"
 "gopkg.in/yaml.v3"
)

const defaults = `default_cache:
  ttl: 600s
  stale: 600s
  timeout:
    backend: 30s
    cache: 30s
api:
  souin:
    enable: true
log_level: fatal
`

func configuration(path string) *middleware.BaseConfiguration {
 data := []byte(defaults)
 if path != "" { var err error; data, err = os.ReadFile(path); if err != nil { panic(err) } }
 c := &middleware.BaseConfiguration{}
 if err := yaml.Unmarshal(data, c); err != nil { panic(err) }
 if c.DefaultCache == nil { panic("default_cache is required") }
 return c
}

func main() {
 origin := flag.String("origin", "", "absolute HTTP origin URL")
 listen := flag.String("listen", "127.0.0.1:8000", "first shared cache listener")
 peer := flag.String("peer", "127.0.0.1:8001", "second shared cache listener")
 isolated := flag.String("isolated", "127.0.0.1:8002", "independent cache listener")
 config := flag.String("cache-config", "", "optional YAML file replacing the default ttl=600s, stale=600s, enabled Souin API configuration")
 flag.Parse()
 u, err := url.Parse(*origin)
 if err != nil || u.Scheme != "http" || u.Host == "" { fmt.Fprintln(os.Stderr, "--origin must be an absolute HTTP URL"); os.Exit(2) }
 core.ResetRegisteredStorages()
 first := middleware.NewHTTPCacheHandler(configuration(*config))
 second := middleware.NewHTTPCacheHandler(configuration(*config))
 core.ResetRegisteredStorages()
 third := middleware.NewHTTPCacheHandler(configuration(*config))
 addresses := []string{*listen, *peer, *isolated}
 handlers := []*middleware.SouinBaseHandler{first,second,third}
 listeners := []net.Listener{}
 for _, address := range addresses { l,e:=net.Listen("tcp",address); if e!=nil { panic(e) }; listeners=append(listeners,l) }
 errors := make(chan error, 3)
 for i, h := range handlers {
  proxy := httputil.NewSingleHostReverseProxy(u)
  proxy.Transport = &http.Transport{Proxy:nil}
  server := &http.Server{Handler:http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
   e := h.ServeHTTP(w,r,func(w http.ResponseWriter,r *http.Request) error { proxy.ServeHTTP(w,r); return nil })
   if e != nil { http.Error(w,"origin request failed",http.StatusBadGateway) }
  })}
  go func(l net.Listener) { errors <- server.Serve(l) }(listeners[i])
 }
 fmt.Println("READY")
 if e:= <- errors; e!=nil { panic(e) }
}
