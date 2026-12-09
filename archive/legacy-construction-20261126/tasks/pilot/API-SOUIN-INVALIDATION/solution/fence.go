package storage

// Coordination spans all handlers using the same physical storage objects.
// The mutex protects publication and invalidation, never origin I/O.
import (
 "context"
 "net/http"
 "regexp"
 "sync"
 "time"
 "github.com/darkweak/souin/pkg/storage/types"
 "github.com/darkweak/storages/core"
 "google.golang.org/protobuf/proto"
)

type Selector struct { Kind string; Value string; Pattern *regexp.Regexp }
type fillTicket struct { generation uint64; poolGeneration uint64 }
type ticketKey struct{}
type invalidationRecord struct { generation uint64; storers []types.Storer; selectors []Selector }
var coordination = struct {
 sync.Mutex
 generation uint64
 domains map[types.Storer]uint64
 active map[uint64]int
 records []invalidationRecord
}{active:make(map[uint64]int),domains:make(map[types.Storer]uint64)}

func BeginFill(r *http.Request,storers []types.Storer) (*http.Request,func()) {
 coordination.Lock()
 generation:=coordination.generation
 poolGeneration:=uint64(0)
 for _,storer:=range storers {if coordination.domains[storer]>poolGeneration {poolGeneration=coordination.domains[storer]}}
 coordination.active[generation]++
 coordination.Unlock()
 return r.WithContext(context.WithValue(r.Context(),ticketKey{},fillTicket{generation,poolGeneration})),func(){
  coordination.Lock();defer coordination.Unlock()
  coordination.active[generation]--
  if coordination.active[generation]==0 { delete(coordination.active,generation) }
  minimum:=coordination.generation
  for g:=range coordination.active { if g<minimum { minimum=g } }
  kept:=coordination.records[:0]
  for _,record:=range coordination.records { if record.generation>minimum { kept=append(kept,record) } }
  coordination.records=kept
 }
}

func FillGeneration(r *http.Request) uint64 {
 if t,ok:=r.Context().Value(ticketKey{}).(fillTicket);ok{return t.poolGeneration}
 coordination.Lock();defer coordination.Unlock();return coordination.generation
}

func sameStorage(a,b []types.Storer) bool {
 for _,x:=range a { for _,y:=range b { if x==y {return true} } }
 return false
}

func PublishFill(r *http.Request,storers []types.Storer,key string,groups []string,publish func()) bool {
 coordination.Lock();defer coordination.Unlock()
 generation:=coordination.generation
 if ticket,ok:=r.Context().Value(ticketKey{}).(fillTicket);ok {generation=ticket.generation}
 for _,record:=range coordination.records {
  if record.generation<=generation || !sameStorage(record.storers,storers) {continue}
  for _,s:=range record.selectors {
   if s.Kind=="key" && s.Pattern.MatchString(key) {return false}
   if s.Kind=="group" {for _,g:=range groups {if g==s.Value{return false}}}
  }
 }
 publish();return true
}

func InvalidateBatch(storers []types.Storer,selectors []Selector,invalidate func() int) int {
 coordination.Lock();defer coordination.Unlock()
 if len(selectors)>0 {
  coordination.generation++
  for _,storer:=range storers {coordination.domains[storer]=coordination.generation}
  if len(coordination.active)>0 {coordination.records=append(coordination.records,invalidationRecord{coordination.generation,append([]types.Storer(nil),storers...),append([]Selector(nil),selectors...)})} else {coordination.records=nil}
 }
 return invalidate()
}

// RemoveResponse removes one representation and all references to that exact
// representation, preserving sibling Vary entries and unrelated responses.
func RemoveResponse(storers []types.Storer,key string) {
 for _,storer:=range storers {
  if exact,ok:=storer.(interface{RemoveResponse(string)});ok {exact.RemoveResponse(key);continue}
  storer.Delete(key)
  for base,value:=range storer.MapKeys(core.MappingKeyPrefix) {
   mapping:=&core.StorageMapper{}
   if proto.Unmarshal([]byte(value),mapping)!=nil {continue}
   changed:=false
   for k,v:=range mapping.Mapping {if k==key || v.RealKey==key {delete(mapping.Mapping,k);changed=true}}
   if !changed {continue}
   full:=core.MappingKeyPrefix+base
   if len(mapping.Mapping)==0 {storer.Delete(full)} else if b,e:=proto.Marshal(mapping);e==nil {_=storer.Set(full,b,365*24*time.Hour)}
  }
 }
}
