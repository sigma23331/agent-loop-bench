package api

import (
 "encoding/json"
 "bytes"
 "io"
 "net/http"
 "net/url"
 "regexp"
 "strings"
 "unicode/utf8"
 "github.com/darkweak/souin/pkg/storage"
 "github.com/darkweak/souin/pkg/surrogate/providers"
)

func batchResponse(w http.ResponseWriter,code int,value any) { w.Header().Set("Content-Type","application/json");w.WriteHeader(code);_=json.NewEncoder(w).Encode(value) }

func (s *SouinAPI) batchInvalidate(w http.ResponseWriter,r *http.Request) {
 if r.Method!=http.MethodPost {w.Header().Set("Allow","POST");batchResponse(w,405,map[string]string{"error":"method_not_allowed"});return}
 defer r.Body.Close()
 body,readErr:=io.ReadAll(r.Body)
 if readErr!=nil || !utf8.Valid(body) {batchResponse(w,400,map[string]string{"error":"invalid_json"});return}
 decoder:=json.NewDecoder(bytes.NewReader(body))
 var raw json.RawMessage
 if decoder.Decode(&raw)!=nil {batchResponse(w,400,map[string]string{"error":"invalid_json"});return}
 var trailing any
 if decoder.Decode(&trailing)!=io.EOF {batchResponse(w,400,map[string]string{"error":"invalid_json"});return}
 invalid:=func(){batchResponse(w,422,map[string]string{"error":"invalid_selectors"})}
 var object map[string]json.RawMessage
 if json.Unmarshal(raw,&object)!=nil || len(object)!=1 {invalid();return}
 listRaw,ok:=object["selectors"]
 if !ok || len(listRaw)==0 || listRaw[0]!='[' {invalid();return}
 var list []map[string]json.RawMessage
 if json.Unmarshal(listRaw,&list)!=nil || len(list)>128 {invalid();return}
 selectors:=make([]storage.Selector,0,len(list))
 for _,entry:=range list {
  if len(entry)!=2 {invalid();return}
  var kind,value string
  if json.Unmarshal(entry["kind"],&kind)!=nil || json.Unmarshal(entry["value"],&value)!=nil || value=="" || len(value)>1024 || !utf8.ValidString(value) {invalid();return}
  sel:=storage.Selector{Kind:kind,Value:value}
  switch kind {
  case "key":
   pattern,e:=regexp.Compile(value);if e!=nil {invalid();return};sel.Pattern=pattern
  case "group":
   if strings.ContainsAny(value,", \t\r\n\v\f") {invalid();return}
  default:invalid();return
  }
  selectors=append(selectors,sel)
 }
 count:=storage.InvalidateBatch(s.storers,selectors,func()int{
  available:=map[string]bool{}
  for _,key:=range s.GetAll(){available[key]=true}
  selected:=map[string]bool{}
  groups:=s.surrogateStorage.List()
  for _,selector:=range selectors {
   if selector.Kind=="key" {for key:=range available {if selector.Pattern.MatchString(key){selected[key]=true}}} else {
    for _,encoded:=range strings.Split(groups[selector.Value],",") {
     key,e:=url.QueryUnescape(encoded);if e==nil && available[key] {selected[key]=true}
    }
   }
  }
  for key:=range selected {storage.RemoveResponse(s.storers,key)}
  if len(selected)>0 {providers.RemoveMembers(s.surrogateStorage,selected)}
  return len(selected)
 })
 batchResponse(w,200,map[string]int{"invalidated":count})
}
