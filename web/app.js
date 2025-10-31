function byId(id){return document.getElementById(id)}
// Determine API base: if input empty -> same-origin (relative),
// if value starts with http -> use as-is, else treat as domain with https
function apiBase(){
  const el = byId('apiDomain')
  const raw = el ? (el.value||'').trim() : ''
  if(!raw){ return '' } // same-origin relative
  if(/^https?:\/\//i.test(raw)){ return raw.replace(/\/$/,'') }
  return `https://${raw}`
}

let lastPresign = null
let captchaWidgetId = null
let publicCfg = null

async function initCaptcha(){
  // Fetch sitekey from public-config on same-origin by default
  let cfg
  try{
    const base = apiBase()
    const url = `${base}/api/v1/public-config` || '/api/v1/public-config'
    const res = await fetch(base ? url : '/api/v1/public-config')
    cfg = await res.json()
  }catch{
    // API may be temporarily unreachable; skip silently
    return
  }
  if(!cfg){ return }
  publicCfg = cfg
  // Demo fallback: simple button that fills a token
  if(!cfg.captcha_enabled && cfg.captcha_demo){
    const cont = byId('captcha-container');
    cont.innerHTML = '<button id="btnDemoCaptcha">Я не робот (демо)</button>'
    document.getElementById('btnDemoCaptcha')?.addEventListener('click', ()=>{ byId('captcha').value = 'ok' })
    // сразу подставим токен, чтобы не было 403
    try{ byId('captcha').value = 'ok' }catch{}
    return
  }
  if(!cfg.captcha_enabled || !cfg.smartcaptcha_sitekey){ return }
  // Wait for script
  const ensure = () => new Promise(resolve => {
    if(window.smartCaptcha){ return resolve() }
    const t = setInterval(() => { if(window.smartCaptcha){ clearInterval(t); resolve() } }, 200)
  })
  await ensure()
  try{
    // cleanup previous widget
    const cont = byId('captcha-container')
    cont.innerHTML = ''
    captchaWidgetId = window.smartCaptcha.render('captcha-container', {
      sitekey: cfg.smartcaptcha_sitekey,
      invisible: false,
      callback: token => { byId('captcha').value = token },
      hl: 'ru'
    })
    const fb = document.getElementById('captcha-fallback'); if(fb) fb.style.display = 'none'
  }catch(e){ console.warn('captcha init failed', e) }
}
// React to domain changes, but also init automatically
try{
  const apiEl = byId('apiDomain')
  if(apiEl){
    apiEl.addEventListener('change', () => { initCaptcha() })
    apiEl.addEventListener('blur', () => { initCaptcha() })
    // Autofill from current host if empty
    if(!apiEl.value && typeof location !== 'undefined' && location.host){
      apiEl.value = location.host
    }
  }
}catch{}
// Initial captcha render
document.addEventListener('DOMContentLoaded', initCaptcha)

// HR login modal from the user page (index)
try{
  const openBtn = document.getElementById('btnOpenHrModal')
  const modal = document.getElementById('hrModal')
  const closeBtn = document.getElementById('hrModalClose')
  const btn = document.getElementById('btnHrLogin')
  const open = ()=>{ if(modal){ modal.style.display = 'flex'; setTimeout(()=>{ document.getElementById('hrLoginUser')?.focus() },0) } }
  const close = ()=>{ if(modal){ modal.style.display = 'none' } }
  if(openBtn){ openBtn.addEventListener('click', open) }
  if(closeBtn){ closeBtn.addEventListener('click', close) }
  if(modal){ modal.addEventListener('click', (e)=>{ if(e.target===modal) close() }) }
  document.addEventListener('keydown', (e)=>{ if(e.key==='Escape') close() })
  if(btn){
    const doLogin = async ()=>{
      try{
        const base = apiBase()
        const username = (document.getElementById('hrLoginUser')?.value||'hr').trim()
        const password = document.getElementById('hrLoginPass')?.value||''
        const res = await fetch(`${base}/api/v1/login` || '/api/v1/login', {
          method:'POST', headers:{ 'Content-Type':'application/json' },
          body: JSON.stringify({ username, password })
        })
        const data = await res.json()
        if(!res.ok){ alert(`Ошибка входа: ${data.error||res.status}`); return }
        // save token and redirect to HR panel
        try{ localStorage.setItem('hr_token', data.access_token) }catch{}
        close(); location.href = 'hr.html'
      }catch(e){ alert('Ошибка: '+e.message) }
    }
    btn.addEventListener('click', doLogin)
    document.getElementById('hrLoginPass')?.addEventListener('keydown', (e)=>{ if(e.key==='Enter') doLogin() })
  }
}catch{}

byId('btnPresign').addEventListener('click', async () => {
  byId('presignOut').textContent = ''
  lastPresign = null
  try{
    const base = apiBase()
    const f = byId('fileInput').files[0]
    const filename = encodeURIComponent(f ? f.name : 'test.jpg')
    const contentType = encodeURIComponent(f ? (f.type || 'application/octet-stream') : 'application/octet-stream')
    const url = `${base}/api/v1/presign-upload?filename=${filename}&contentType=${contentType}` || `/api/v1/presign-upload?filename=${filename}&contentType=${contentType}`
    const res = await fetch(url, { method:'GET' })
    const data = await res.json()
    byId('presignOut').textContent = JSON.stringify(data, null, 2)
    lastPresign = data
    byId('btnUpload').disabled = !(data && data.upload_url)
    if(data && data.object_key){ byId('imagePath').value = data.object_key }
  }catch(e){
    byId('presignOut').textContent = 'Error: ' + e.message
  }
})

byId('btnUpload').addEventListener('click', async () => {
  const out = byId('presignOut')
  try{
    if(!lastPresign || !lastPresign.upload_url) throw new Error('Сначала получи presigned URL')
    const f = byId('fileInput').files[0]
    if(!f) throw new Error('Выбери файл')
    const res = await fetch(lastPresign.upload_url, {
      method:'PUT',
      headers: { 'Content-Type': f.type || 'application/octet-stream' },
      body: f
    })
    out.textContent += `\n\nUpload status: ${res.status}`
    if(!res.ok){ throw new Error('Загрузка не удалась (проверь CORS на бакете)') }
  }catch(e){
    out.textContent += `\nError: ${e.message}`
  }
})

byId('btnUploadApi').addEventListener('click', async () => {
  const out = byId('presignOut')
  try{
    const base = apiBase()
    const f = byId('fileInput').files[0]
    if(!f) throw new Error('Выбери файл')
    const buf = await f.arrayBuffer()
    const b64 = btoa(String.fromCharCode(...new Uint8Array(buf)))
    const url = base ? `${base}/api/v1/upload` : '/api/v1/upload'
    const res = await fetch(url, {
      method:'POST',
      headers:{ 'Content-Type':'application/json' },
      body: JSON.stringify({ filename: f.name, contentType: f.type || 'application/octet-stream', data_base64: b64 })
    })
    const text = await res.text(); let data
    try{ data = JSON.parse(text) }catch{ data = { raw:text } }
    out.textContent = JSON.stringify({ status: res.status, data }, null, 2)
    if(res.ok && data.object_key){ byId('imagePath').value = data.object_key }
  }catch(e){ out.textContent = 'Error: ' + e.message }
})

byId('btnInsight').addEventListener('click', async () => {
  byId('insightOut').textContent = ''
  byId('ok').style.display = 'none'
  byId('err').style.display = 'none'
  try{
    const base = apiBase()
    // If widget is present, request a fresh token (interactive if needed)
    try{
      if(captchaWidgetId != null && window.smartCaptcha){
        byId('captcha').value = ''
        window.smartCaptcha.execute(captchaWidgetId)
        // Wait a bit for callback to set token
        await new Promise(r => setTimeout(r, 500))
      }
    }catch{}
    const body = {
      category: byId('category').value.trim() || 'general',
      text: byId('text').value.trim() || 'demo insight',
      sentiment: Math.max(-2, Math.min(2, parseInt(byId('sentiment').value || '0', 10))),
      image_path: byId('imagePath').value.trim() || null,
      client_key: undefined
    }
    const headers = { 'Content-Type':'application/json' }
    let captcha = byId('captcha').value.trim()
    if((!captcha || captcha.length===0) && publicCfg && publicCfg.captcha_demo){
      captcha = 'ok'
      try{ byId('captcha').value = captcha }catch{}
    }
    if(captcha){ headers['X-SmartCaptcha-Token'] = captcha }
    const url = base ? `${base}/api/v1/insights` : '/api/v1/insights'
    const res = await fetch(url, {
      method:'POST',
      headers,
      body: JSON.stringify(body)
    })
    const text = await res.text()
    let data
    try{ data = JSON.parse(text) }catch{ data = { raw:text } }
    byId('insightOut').textContent = JSON.stringify({ status: res.status, data }, null, 2)
    if(res.status === 201 || res.status === 202){
      byId('ok').style.display = 'block'
      // очистим форму
      byId('text').value = ''
      byId('imagePath').value = ''
      byId('fileInput').value = ''
    } else {
      byId('err').textContent = data && data.error ? data.error : 'Ошибка отправки'
      byId('err').style.display = 'block'
    }
  }catch(e){
    byId('insightOut').textContent = 'Error: ' + e.message
    byId('err').textContent = e.message
    byId('err').style.display = 'block'
  }
})
