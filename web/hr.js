function byId(id){return document.getElementById(id)}
// API base: empty -> same-origin, http(s) -> as-is, else https://domain
function apiBase(){
  const el = byId('apiDomain')
  const raw = el ? (el.value||'').trim() : ''
  if(!raw) return ''
  if(/^https?:\/\//i.test(raw)) return raw.replace(/\/$/,'')
  return `https://${raw}`
}
function authHeaders(){
  const t = byId('token').value.trim()
  return t ? { 'Authorization': `Bearer ${t}` } : {}
}

function loadToken(){
  const t = localStorage.getItem('hr_token')
  if(t){ byId('token').value = t }
}
function saveToken(t){
  localStorage.setItem('hr_token', t)
  byId('token').value = t
}

function sentimentBadge(v){
  let txt = '0'; let bg = '#1f2a44'
  if(v > 0){ txt = `+${v}`; bg = '#064e3b' }
  if(v < 0){ txt = `${v}`; bg = '#7f1d1d' }
  return `<span style="display:inline-block;padding:2px 8px;border-radius:999px;background:${bg};color:#fff">${txt}</span>`
}
function categoryBadge(c){
  return `<span class=\"badge\">${c || '—'}</span>`
}

function renderList(items){
  const tbody = byId('listTableBody')
  if(!tbody) return
  tbody.innerHTML = (items||[]).map(it => {
    const dt = new Date((it.created_at||0)*1000)
    const t = isNaN(dt.getTime()) ? '—' : dt.toLocaleString()
    const safeTitle = (it.text||'').replace(/&/g,'&amp;').replace(/</g,'&lt;')
    const short = (it.text||'').length > 200 ? (it.text||'').slice(0,200) + '…' : (it.text||'')
    return `<tr>
      <td style=\"padding:6px;border-bottom:1px solid #1f2a44\">${t}</td>
      <td style=\"padding:6px;border-bottom:1px solid #1f2a44\">${categoryBadge(it.category)}</td>
      <td style=\"padding:6px;border-bottom:1px solid #1f2a44\">${sentimentBadge(it.sentiment)}</td>
      <td style=\"padding:6px;border-bottom:1px solid #1f2a44;max-width:520px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap\" title=\"${safeTitle}\">${short}</td>
      <td style=\"padding:6px;border-bottom:1px solid #1f2a44\">${it.has_image? '🖼️' : ''}</td>
    </tr>`
  }).join('')
}

// Modal wiring
try{
  const modal = document.getElementById('hrModal')
  const open = ()=>{ if(modal){ modal.style.display = 'flex'; setTimeout(()=>{ byId('loginUser')?.focus() },0) } }
  const close = ()=>{ if(modal){ modal.style.display = 'none' } }
  document.getElementById('hrModalClose')?.addEventListener('click', close)
  modal?.addEventListener('click', (e)=>{ if(e.target===modal) close() })
  document.addEventListener('keydown', (e)=>{ if(e.key==='Escape') close() })
  // If there is no token on load, open login modal automatically
  if(!localStorage.getItem('hr_token')){ open() }
}catch{}

const btnLogin = document.getElementById('btnLogin')
if(btnLogin){
  const doLogin = async () => {
    try{
      const base = apiBase()
      const username = byId('loginUser').value.trim() || 'hr'
      const password = byId('loginPass').value
      const res = await fetch(`${base}/api/v1/login` || '/api/v1/login', {
        method:'POST', headers:{ 'Content-Type':'application/json' },
        body: JSON.stringify({ username, password })
      })
      const data = await res.json()
      if(!res.ok){ alert(`Ошибка входа: ${data.error||res.status}`); return }
      saveToken(data.access_token)
      try{ document.getElementById('hrModal').style.display='none' }catch{}
      // enable seed button when auth is present
      try{ const b = document.getElementById('btnSeed'); if(b) b.disabled = false }catch{}
      // авто-обновление метрик за сегодня, при отсутствии данных — автосидинг
      const today = new Date().toISOString().slice(0,10)
      try{
        await loadSummaryFor(today)
      }catch{}
      // Проверим, есть ли данные; если ноль — добавим демо
      try{
        const base2 = apiBase()
        const resSum = await fetch(`${base2}/api/v1/insights/summary?date=${encodeURIComponent(today)}` || `/api/v1/insights/summary?date=${encodeURIComponent(today)}`, { headers:{...authHeaders()} })
        const s = await resSum.json()
        if((s?.total_insights||0) === 0){
          const seedRes = await fetch(`${base2}/api/v1/admin/seed?count=200&days=14` || '/api/v1/admin/seed?count=200&days=14', { method:'POST', headers:{...authHeaders()} })
          const seedJson = await seedRes.json().catch(()=>({}))
          const inserted = (seedJson && (seedJson.inserted ?? 0)) || 0
          if(inserted>0){ try{ alert(`Добавлено демо‑записей: ${inserted}`) }catch{} }
          await loadSummaryFor(today)
        }
      }catch{}
    }catch(e){ alert('Ошибка: '+e.message) }
  }
  btnLogin.addEventListener('click', doLogin)
  byId('loginPass')?.addEventListener('keydown', (e)=>{ if(e.key==='Enter') doLogin() })
}

byId('btnList').addEventListener('click', async () => {
  const out = byId('listOut'); out.textContent = ''
  try{
    const base = apiBase()
    const q = new URLSearchParams()
    const from = byId('from').value; if(from) q.set('from', from)
    const to = byId('to').value; if(to) q.set('to', to)
    const cat = byId('category').value.trim(); if(cat) q.set('category', cat)
    const limit = byId('limit').value || '20'; q.set('limit', limit)
    const offset = byId('offset').value || '0'; q.set('offset', offset)
    const res = await fetch(`${base}/api/v1/insights?${q.toString()}` || `/api/v1/insights?${q.toString()}`, {
      method:'GET', headers: { ...authHeaders() }
    })
    const text = await res.text(); let data
    try{ data = JSON.parse(text) }catch{ data = { raw:text } }
    if(res.ok && data.items){ renderList(data.items) }
    out.textContent = JSON.stringify({ status: res.status, data }, null, 2)
  }catch(e){ out.textContent = 'Error: ' + e.message }
})

byId('btnSummary').addEventListener('click', async () => {
  const out = byId('sumOut'); out.textContent = ''
  try{
    const base = apiBase()
    const d = byId('sumDate').value
    if(!d) throw new Error('Укажи дату')
    const res = await fetch(`${base}/api/v1/insights/summary?date=${encodeURIComponent(d)}` || `/api/v1/insights/summary?date=${encodeURIComponent(d)}`, {
      method:'GET', headers: { ...authHeaders() }
    })
    const text = await res.text(); let data
    try{ data = JSON.parse(text) }catch{ data = { raw:text } }
    out.textContent = JSON.stringify({ status: res.status, data }, null, 2)
  }catch(e){ out.textContent = 'Error: ' + e.message }
})

async function loadSummaryFor(dateStr){
  const base = apiBase()
  const res = await fetch(`${base}/api/v1/insights/summary?date=${encodeURIComponent(dateStr)}` || `/api/v1/insights/summary?date=${encodeURIComponent(dateStr)}`, { headers:{...authHeaders()} })
  const data = await res.json()
  // Заполним блоки
  byId('statTotal').textContent = data.total_insights ?? '0'
  byId('statAvg').textContent = (data.avg_sentiment ?? 0).toString()
  const cats = (data.top_categories || [])
  const totalCnt = cats.reduce((s,c)=>s+(c.cnt||0),0) || 1
  byId('cats').innerHTML = cats.map(c => {
    const pct = Math.round((c.cnt||0) * 100 / totalCnt)
    return `<div style="margin:6px 0">${c.category || '—'} — ${pct}%<div class="bar"><span style="width:${pct}%"></span></div></div>`
  }).join('') || '<div class="help">Нет данных</div>'
}

byId('btnToday').addEventListener('click', async () => {
  const today = new Date().toISOString().slice(0,10)
  try{ await loadSummaryFor(today) }catch(e){ alert('Ошибка: '+e.message) }
})

byId('btnWeek').addEventListener('click', async () => {
  const base = apiBase()
  const now = new Date()
  const to = now.toISOString().slice(0,10)
  const from = new Date(now.getTime() - 6*24*3600*1000).toISOString().slice(0,10)
  const q = new URLSearchParams({ from, to, limit:'100', offset:'0' })
  const res = await fetch(`${base}/api/v1/insights?${q.toString()}` || `/api/v1/insights?${q.toString()}`, { headers:{...authHeaders()} })
  const text = await res.text(); let data
  try{ data = JSON.parse(text) }catch{ data = { raw:text } }
  if(res.ok && data.items){ renderList(data.items) }
  byId('listOut').textContent = JSON.stringify({ status: res.status, data }, null, 2)
})

// Init
loadToken()
try{
  const el = byId('apiDomain')
  if(el && !el.value && typeof location !== 'undefined' && location.host){ el.value = location.host }
}catch{}
// If we already have a token, auto-load today's metrics and week list
document.addEventListener('DOMContentLoaded', async () => {
  if(byId('token').value.trim()){
    try{ const today = new Date().toISOString().slice(0,10); await loadSummaryFor(today) }catch{}
    try{ byId('btnWeek').click() }catch{}
  }
})

const btnSeed = document.getElementById('btnSeed')
if(btnSeed){
  // disable when no token
  try{ btnSeed.disabled = !byId('token').value.trim() }catch{}
  // react to manual token pasting
  byId('token').addEventListener('input', ()=>{ try{ btnSeed.disabled = !byId('token').value.trim() }catch{} })
  btnSeed.addEventListener('click', async () => {
    try{
      const base = apiBase()
      const url = base ? `${base}/api/v1/admin/seed?count=100&days=7` : '/api/v1/admin/seed?count=100&days=7'
      const res = await fetch(url, { method:'POST', headers:{...authHeaders()} })
      const text = await res.text(); let data
      try{ data = JSON.parse(text) }catch{ data = {} }
      if(!res.ok){ alert(`Ошибка: ${data.error||res.status}`); return }
      const inserted = (data && (data.inserted ?? data.count ?? data.created)) || 0
      alert(`Добавлено записей: ${inserted}`)
      const today = new Date().toISOString().slice(0,10)
      await loadSummaryFor(today)
    }catch(e){ alert('Ошибка: '+e.message) }
  })
}
