"""Small functional client for the restored static UI surface."""
INDEX = '''<!doctype html><html><head><meta charset="utf-8"><title>Timberlake</title></head>
<body><h1>Timberlake</h1><button id="refresh">Refresh</button><p id="status"></p>
<table><thead><tr><th>Cluster</th><th>Job</th><th>State</th><th>Action</th></tr></thead>
<tbody id="jobs"></tbody></table><h2>Job details</h2><pre id="details"></pre>
<script src="/static/app.js"></script></body></html>'''
APP = '''const byId = id => document.getElementById(id);
async function api(path, options) {
  const r = await fetch(path, options);
  if (!r.ok) throw new Error(await r.text());
  return r.status === 204 ? null : r.json();
}
async function refresh() {
  try {
    const rows = await api('/legacy/jobs');
    byId('jobs').replaceChildren();
    for (const job of rows) {
      const tr = document.createElement('tr');
      for (const value of [job.cluster, job.details.name, job.details.state]) {
        const td = document.createElement('td'); td.textContent = value; tr.append(td);
      }
      const td = document.createElement('td');
      const base = '/jobs/' + encodeURIComponent(job.cluster) + '/' + encodeURIComponent(job.details.id);
      const details = document.createElement('button'); details.textContent = 'Details';
      details.onclick = async () => {
        try {
          const data = await api(base);
          byId('details').textContent = JSON.stringify(data, null, 2);
          if (data.flowID) {
            const flow = await api('/flows/' + encodeURIComponent(job.cluster) + '/' + encodeURIComponent(data.flowID));
            byId('details').textContent += '\\nFlow: ' + JSON.stringify(flow, null, 2);
          }
        } catch (e) { byId('status').textContent = e.message; }
      };
      const kill = document.createElement('button'); kill.textContent = 'Kill';
      kill.disabled = !['NEW','ACCEPTED','RUNNING'].includes(job.details.state);
      kill.onclick = async () => {
        try {
          await api('/legacy' + base + '/kill', {method:'POST',headers:{'Content-Type':'application/json'},
                    body:JSON.stringify({now:Date.now()})}); await refresh();
        } catch (e) { byId('status').textContent = e.message; }
      };
      td.append(details, kill); tr.append(td); byId('jobs').append(tr);
    }
    byId('status').textContent = rows.length + ' jobs';
  } catch (e) { byId('status').textContent = e.message; }
}
byId('refresh').onclick = refresh;
new EventSource('/sse').addEventListener('job.updated', refresh);
refresh();'''
