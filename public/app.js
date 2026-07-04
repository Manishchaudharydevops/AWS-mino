// ---------- state & helpers ----------
function apiKey() {
  return localStorage.getItem("mc_apikey") || "";
}
async function api(path, opts = {}) {
  const res = await fetch(path, {
    ...opts,
    headers: {
      "Content-Type": "application/json",
      "x-api-key": apiKey(),
      ...(opts.headers || {}),
    },
  });
  let data;
  try { data = await res.json(); } catch { data = null; }
  if (!res.ok) throw new Error((data && data.error) || res.statusText);
  return data;
}

// ---------- nav ----------
document.querySelectorAll(".nav-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".nav-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    document.querySelectorAll(".tab").forEach(t => t.classList.add("hidden"));
    document.getElementById(`tab-${btn.dataset.tab}`).classList.remove("hidden");
    document.getElementById("page-title").textContent = btn.textContent;
  });
});

async function checkApi() {
  const el = document.getElementById("api-status");
  try {
    const res = await fetch("/health");
    const data = await res.json();
    el.textContent = `API online · storage: ${data.storage} · routes: ${data.routes.join(", ")}`;
  } catch {
    el.textContent = "API unreachable";
  }
}
checkApi();
setInterval(checkApi, 10000);

// ---------- setup ----------
function saveKey() {
  const key = document.getElementById("api-key").value.trim();
  localStorage.setItem("mc_apikey", key);
  alert("Saved. You're ready to use the console.");
}
async function signup() {
  const username = document.getElementById("signup-username").value.trim();
  const out = document.getElementById("signup-output");
  try {
    const res = await fetch("/auth/signup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username }),
    });
    const data = await res.json();
    out.textContent = JSON.stringify(data, null, 2);
    if (data.apiKey) document.getElementById("api-key").value = data.apiKey;
  } catch (e) {
    out.textContent = "Error: " + e.message;
  }
}

window.addEventListener("DOMContentLoaded", () => {
  const key = localStorage.getItem("mc_apikey");
  if (key) document.getElementById("api-key").value = key;
});

// ---------- S3 ----------
async function createBucket() {
  const name = document.getElementById("s3-bucket-name").value.trim();
  try { await api("/s3/buckets", { method: "POST", body: JSON.stringify({ name }) }); listBuckets(); }
  catch (e) { alert(e.message); }
}
async function listBuckets() {
  const el = document.getElementById("s3-bucket-list");
  try {
    const data = await api("/s3/buckets");
    el.innerHTML = data.buckets.map(b => `<div class="list-item"><span>${b}</span></div>`).join("") || "<div class='meta'>no buckets yet</div>";
  } catch (e) { el.textContent = e.message; }
}
async function uploadObject() {
  const bucket = document.getElementById("s3-upload-bucket").value.trim();
  const key = document.getElementById("s3-upload-key").value.trim();
  const fileInput = document.getElementById("s3-upload-file");
  const out = document.getElementById("s3-upload-output");
  const form = new FormData();
  if (fileInput.files[0]) form.append("file", fileInput.files[0]);
  try {
    const res = await fetch(`/s3/buckets/${bucket}/objects/${key}`, {
      method: "PUT",
      headers: { "x-api-key": apiKey() },
      body: form,
    });
    out.textContent = JSON.stringify(await res.json(), null, 2);
  } catch (e) { out.textContent = "Error: " + e.message; }
}
async function listObjects() {
  const bucket = document.getElementById("s3-list-bucket").value.trim();
  const el = document.getElementById("s3-object-list");
  try {
    const data = await api(`/s3/buckets/${bucket}/objects`);
    el.innerHTML = data.objects.map(o => `<div class="list-item"><span>${o.key}</span><span class="meta">${o.size} bytes</span></div>`).join("") || "<div class='meta'>empty</div>";
  } catch (e) { el.textContent = e.message; }
}

// ---------- EC2 ----------
async function launchInstance() {
  const type = document.getElementById("ec2-type").value;
  try { await api("/ec2/instances", { method: "POST", body: JSON.stringify({ type }) }); listInstances(); }
  catch (e) { alert(e.message); }
}
async function listInstances() {
  const el = document.getElementById("ec2-list");
  try {
    const data = await api("/ec2/instances");
    el.innerHTML = data.instances.map(i => `
      <div class="list-item">
        <span>${i.id} · ${i.type} · ${i.ip || "no ip yet"}</span>
        <span>
          <span class="badge ${i.status}">${i.status}</span>
          <button onclick="stopInstance('${i.id}')">Stop</button>
          <button onclick="terminateInstance('${i.id}')">Terminate</button>
        </span>
      </div>`).join("") || "<div class='meta'>no instances</div>";
  } catch (e) { el.textContent = e.message; }
}
async function stopInstance(id) { await api(`/ec2/instances/${id}/stop`, { method: "POST" }); listInstances(); }
async function terminateInstance(id) { await api(`/ec2/instances/${id}`, { method: "DELETE" }); listInstances(); }

// ---------- Lambda ----------
async function deployFunction() {
  const name = document.getElementById("fn-name").value.trim();
  const code = document.getElementById("fn-code").value;
  try { await api("/lambda/functions", { method: "POST", body: JSON.stringify({ name, code }) }); listFunctions(); }
  catch (e) { alert(e.message); }
}
async function listFunctions() {
  const el = document.getElementById("fn-list");
  try {
    const data = await api("/lambda/functions");
    el.innerHTML = data.functions.map(f => `<div class="list-item"><span>${f}</span></div>`).join("") || "<div class='meta'>no functions</div>";
  } catch (e) { el.textContent = e.message; }
}
async function invokeFunction() {
  const name = document.getElementById("invoke-name").value.trim();
  const out = document.getElementById("invoke-output");
  let payload = {};
  try { payload = JSON.parse(document.getElementById("invoke-payload").value); } catch {}
  try {
    const data = await api(`/lambda/functions/${name}/invoke`, { method: "POST", body: JSON.stringify(payload) });
    out.textContent = JSON.stringify(data, null, 2);
  } catch (e) { out.textContent = "Error: " + e.message; }
}

// ---------- SQS ----------
async function createQueue() {
  const name = document.getElementById("sqs-name").value.trim();
  try { await api("/sqs/queues", { method: "POST", body: JSON.stringify({ name }) }); listQueues(); }
  catch (e) { alert(e.message); }
}
async function listQueues() {
  const el = document.getElementById("sqs-list");
  try {
    const data = await api("/sqs/queues");
    el.innerHTML = data.queues.map(q => `<div class="list-item"><span>${q.name}</span><span class="meta">${q.approxSize} messages</span></div>`).join("") || "<div class='meta'>no queues</div>";
  } catch (e) { el.textContent = e.message; }
}
async function sendMessage() {
  const name = document.getElementById("sqs-send-name").value.trim();
  let body = document.getElementById("sqs-send-body").value;
  try { body = JSON.parse(body); } catch {}
  try { await api(`/sqs/queues/${name}/messages`, { method: "POST", body: JSON.stringify({ body }) }); alert("sent"); }
  catch (e) { alert(e.message); }
}
async function receiveMessages() {
  const name = document.getElementById("sqs-recv-name").value.trim();
  const el = document.getElementById("sqs-messages");
  try {
    const data = await api(`/sqs/queues/${name}/messages?max=10`);
    el.innerHTML = data.messages.map(m => `
      <div class="list-item">
        <span>${JSON.stringify(m.body)}</span>
        <button onclick="ackMessage('${name}','${m.id}')">Delete</button>
      </div>`).join("") || "<div class='meta'>no visible messages</div>";
  } catch (e) { el.textContent = e.message; }
}
async function ackMessage(queue, id) { await api(`/sqs/queues/${queue}/messages/${id}`, { method: "DELETE" }); receiveMessages(); }

// ---------- DynamoDB ----------
async function createTable() {
  const name = document.getElementById("dyn-table-name").value.trim();
  try { await api("/dynamo/tables", { method: "POST", body: JSON.stringify({ name }) }); listTables(); }
  catch (e) { alert(e.message); }
}
async function listTables() {
  const el = document.getElementById("dyn-table-list");
  try {
    const data = await api("/dynamo/tables");
    el.innerHTML = data.tables.map(t => `<div class="list-item"><span>${t.name}</span><span class="meta">${t.itemCount} items</span></div>`).join("") || "<div class='meta'>no tables</div>";
  } catch (e) { el.textContent = e.message; }
}
async function putItem() {
  const table = document.getElementById("dyn-put-table").value.trim();
  const key = document.getElementById("dyn-put-key").value.trim();
  let item = {};
  try { item = JSON.parse(document.getElementById("dyn-put-item").value); } catch {}
  try { await api(`/dynamo/tables/${table}/items/${key}`, { method: "PUT", body: JSON.stringify(item) }); alert("saved"); }
  catch (e) { alert(e.message); }
}
async function listItems() {
  const table = document.getElementById("dyn-items-table").value.trim();
  const el = document.getElementById("dyn-items-list");
  try {
    const data = await api(`/dynamo/tables/${table}/items`);
    el.innerHTML = data.items.map(i => `<div class="list-item"><span>${JSON.stringify(i)}</span></div>`).join("") || "<div class='meta'>no items</div>";
  } catch (e) { el.textContent = e.message; }
}

// ---------- Monitor ----------
async function loadMetrics() {
  const el = document.getElementById("metrics-view");
  try {
    const data = await api("/monitor/metrics");
    el.innerHTML = Object.entries(data.metrics).map(([svc, m]) =>
      `<div class="list-item"><span>${svc}</span><span class="meta">${m.total} requests · ${m.errors} errors</span></div>`
    ).join("") || "<div class='meta'>no metrics yet</div>";
  } catch (e) { el.textContent = e.message; }
}
async function loadLogs() {
  const el = document.getElementById("logs-view");
  try {
    const data = await api("/monitor/logs?limit=50");
    el.innerHTML = data.logs.map(l =>
      `<div class="list-item"><span>[${l.service}] ${l.message}</span><span class="badge ${l.level === 'error' ? 'error' : 'ok'}">${l.level}</span></div>`
    ).join("") || "<div class='meta'>no logs yet</div>";
  } catch (e) { el.textContent = e.message; }
}
