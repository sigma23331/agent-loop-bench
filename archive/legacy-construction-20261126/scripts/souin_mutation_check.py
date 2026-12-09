#!/usr/bin/env python3
"""Apply one directed wrong implementation (or a legal JSON presentation variant).
Only used in disposable no-model control containers after installing Oracle.
"""
import argparse
from pathlib import Path

def change(path,old,new,count=1):
 p=Path('/app')/path;s=p.read_text();assert s.count(old)==count,(path,old,s.count(old));p.write_text(s.replace(old,new))
def in_function(path,function,old,new):
 p=Path('/app')/path;s=p.read_text();start=s.index(function);i=s.index(old,start);p.write_text(s[:i]+s[i:].replace(old,new,1))
p=argparse.ArgumentParser();p.add_argument('variant',choices=['no_fence','old_singleflight','break_compatibility','partial_validation','stale_memberships','global_drop','positive_json']);a=p.parse_args()
if a.variant=='no_fence':
 in_function('pkg/storage/fence.go','func PublishFill','for _, record := range coordination.records {','for _, record := range []invalidationRecord{} {')
elif a.variant=='old_singleflight':
 change('pkg/middleware/middleware.go','fmt.Sprintf("%s@%d", cachedKey, storage.FillGeneration(rq))','cachedKey',2)
elif a.variant=='break_compatibility':
 in_function('pkg/rfc/cache_status.go','func GetCacheKeyFromCtx','return ""','return "*****"')
elif a.variant=='partial_validation':
 change('pkg/api/batch.go','selectors = append(selectors, sel)','selectors = append(selectors, sel)\nif sel.Pattern != nil { for _, key := range s.GetAll() { if sel.Pattern.MatchString(key) { storage.RemoveResponse(s.storers,key) } } }')
elif a.variant=='stale_memberships':
 change('pkg/api/batch.go','providers.RemoveMembers(s.surrogateStorage, selected)','if false { providers.RemoveMembers(s.surrogateStorage, selected) }')
elif a.variant=='global_drop':
 in_function('pkg/storage/fence.go','func PublishFill','for _, s := range record.selectors {','return false\nfor _, s := range record.selectors {')
elif a.variant=='positive_json':
 change('pkg/api/batch.go','_ = json.NewEncoder(w).Encode(value)','encoder := json.NewEncoder(w)\nencoder.SetIndent("", "  ")\n_ = encoder.Encode(value)')
print(a.variant)
