package storage

import (
 "strings"
 "github.com/darkweak/storages/core"
 "google.golang.org/protobuf/proto"
)

// RemoveResponse handles the default provider's raw mapping representation.
// Get/Set operate on expiring items, whereas SetMultiLevel stores mappings as
// raw protobuf bytes. Keep this operation at the representation owner.
func (provider *Default) RemoveResponse(key string) {
 provider.mu.Lock();defer provider.mu.Unlock()
 provider.m.Delete(key)
 provider.m.Range(func(rawKey,value any) bool {
  mappingKey,ok:=rawKey.(string)
  if !ok || !strings.HasPrefix(mappingKey,core.MappingKeyPrefix) {return true}
  bytes,ok:=value.([]byte);if !ok{return true}
  mapping,e:=core.DecodeMapping(bytes);if e!=nil{return true}
  changed:=false
  for k,v:=range mapping.Mapping {if k==key || v.RealKey==key {delete(mapping.Mapping,k);changed=true}}
  if changed {
   if len(mapping.Mapping)==0 {provider.m.Delete(mappingKey)} else if encoded,e:=proto.Marshal(mapping);e==nil {provider.m.Store(mappingKey,encoded)}
  }
  return true
 })
}
