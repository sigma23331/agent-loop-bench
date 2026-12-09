package providers

import (
 "net/http"
 "net/url"
 "strings"
)

func ResponseGroups(provider SurrogateInterface,h http.Header) []string {
 return provider.ParseHeaders(provider.getSurrogateKey(h))
}

// RemoveMembers is additive: existing third-party provider interfaces stay intact.
func RemoveMembers(provider SurrogateInterface,removed map[string]bool) {
 if p,ok:=provider.(interface{ RemoveMembers(map[string]bool) });ok {p.RemoveMembers(removed)}
}

func (s *baseStorage) RemoveMembers(removed map[string]bool) {
 s.mu.Lock();defer s.mu.Unlock()
 for group,value:=range s.List() {
  kept:=[]string{}
  for _,encoded:=range strings.Split(value,souinStorageSeparator) {
   key,e:=url.QueryUnescape(encoded)
   if e!=nil || !removed[key] {if encoded!="" {kept=append(kept,encoded)}}
  }
  if len(kept)==0 {s.Storage.Delete(surrogatePrefix+group)} else {_=s.Storage.Set(surrogatePrefix+group,[]byte(strings.Join(kept,souinStorageSeparator)),s.duration)}
 }
}
