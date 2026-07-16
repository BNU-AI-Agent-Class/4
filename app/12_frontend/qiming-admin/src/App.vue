<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import {
  Activity, Brain, Check, ChevronLeft, ChevronRight, CircleUserRound, Database,
  Download, FileText, Folder, HeartPulse, KeyRound, LogOut, RefreshCw, Save,
  Search, ServerCog, Settings2, ShieldCheck, Users, X,
} from 'lucide-vue-next'
import { api, downloadUrl } from './api'

const token = ref(localStorage.getItem('qiming_admin_token') || '')
const login = reactive({ username: '', password: '', busy: false, error: '' })
const tab = ref('overview')
const loading = ref(false)
const notice = ref('')
const me = ref(null)
const overview = ref(null)
const users = reactive({ items: [], page: 1, pageSize: 30, total: 0, search: '' })
const selectedUser = ref(null)
const config = ref(null)
const apiKeys = reactive({})
const modelOptions = reactive({})
const home = reactive({ root: 'ai_global', entries: [], selected: null, content: '', filter: '' })
const heartbeat = ref(null)
const usage = ref(null)

const tabs = [
  { id: 'overview', label: '总览', icon: Activity },
  { id: 'users', label: '用户', icon: Users },
  { id: 'config', label: '启明配置', icon: Settings2 },
  { id: 'home', label: '启明 Home', icon: Brain },
]

const pageCount = computed(() => Math.max(1, Math.ceil(users.total / users.pageSize)))
const filteredHome = computed(() => {
  const needle = home.filter.trim().toLowerCase()
  return needle ? home.entries.filter((item) => item.path.toLowerCase().includes(needle)) : home.entries
})

async function signIn() {
  login.busy = true
  login.error = ''
  try {
    const { data } = await api.post('/auth/login', { username: login.username, password: login.password })
    if (data.role !== 'admin') throw new Error('该账号不是管理员')
    token.value = data.token
    localStorage.setItem('qiming_admin_token', data.token)
    await bootstrap()
  } catch (error) {
    login.error = error.response?.data?.detail || error.message || '登录失败'
    localStorage.removeItem('qiming_admin_token')
    token.value = ''
  } finally {
    login.busy = false
  }
}

function signOut() {
  localStorage.removeItem('qiming_admin_token')
  token.value = ''
  me.value = null
}

async function bootstrap() {
  try {
    const { data } = await api.get('/auth/me')
    if (data.role !== 'admin') throw new Error('forbidden')
    me.value = data
    await loadOverview()
  } catch {
    signOut()
  }
}

async function withLoading(action, success = '') {
  loading.value = true
  notice.value = ''
  try {
    await action()
    notice.value = success
  } catch (error) {
    notice.value = error.response?.data?.detail || error.message || '操作失败'
  } finally {
    loading.value = false
  }
}

async function selectTab(id) {
  tab.value = id
  if (id === 'overview') await loadOverview()
  if (id === 'users') await loadUsers()
  if (id === 'config') await loadConfig()
  if (id === 'home') await Promise.all([loadHome(), loadHeartbeat(), loadUsage()])
}

async function loadOverview() {
  const { data } = await api.get('/admin/overview')
  overview.value = data
}

async function loadUsers(reset = false) {
  if (reset) users.page = 1
  await withLoading(async () => {
    const { data } = await api.get('/admin/users', { params: { page: users.page, page_size: users.pageSize, search: users.search } })
    Object.assign(users, data)
  })
}

async function openUser(user) {
  const { data } = await api.get(`/admin/users/${user.user_id}`)
  selectedUser.value = data
}

async function resetPassword(user) {
  const password = window.prompt(`为 ${user.username} 设置新密码（至少 6 位）`)
  if (!password) return
  await withLoading(() => api.post(`/admin/users/${user.user_id}/password`, { password }), '密码已更新')
}

async function loadConfig() {
  const { data } = await api.get('/admin/config')
  config.value = data
}

async function saveConfig() {
  await withLoading(async () => {
    const payload = JSON.parse(JSON.stringify(config.value))
    payload.api_keys = { ...apiKeys }
    const { data } = await api.put('/admin/config', payload)
    config.value = data.config
    Object.keys(apiKeys).forEach((key) => { apiKeys[key] = '' })
  }, '配置已热更新')
}

async function discoverModels(provider, force = false) {
  await withLoading(async () => {
    const { data } = await api.get(`/admin/providers/${provider.id}/models`, { params: { force } })
    modelOptions[provider.id] = data
  })
}

async function testProvider(provider) {
  await withLoading(async () => {
    const { data } = await api.post(`/admin/providers/${provider.id}/test`)
    notice.value = data.ok ? `连接成功，${data.latency_ms} ms` : `连接失败：${data.detail}`
  })
}

async function loadHome() {
  const { data } = await api.get('/admin/home/tree', { params: { root: home.root, depth: 6 } })
  home.entries = data.entries
  home.selected = null
  home.content = ''
}

async function openHomeFile(item) {
  if (item.type !== 'file') return
  const { data } = await api.get('/admin/home/file', { params: { root: home.root, path: item.path } })
  home.selected = item
  home.content = data.content
}

async function loadHeartbeat() {
  heartbeat.value = (await api.get('/admin/heartbeat/status')).data
}

async function runHeartbeat(kind) {
  const path = kind === 'global' ? '/admin/heartbeat/global?use_llm=true' : '/admin/heartbeat/all-users?use_llm=true'
  await withLoading(async () => {
    await api.post(path)
    await Promise.all([loadHeartbeat(), loadHome()])
  }, '心跳已完成')
}

async function loadUsage() {
  usage.value = (await api.get('/admin/usage?limit=40')).data
}

onMounted(() => { if (token.value) bootstrap() })
</script>

<template>
  <main v-if="!token" class="login-shell">
    <section class="login-panel">
      <div class="brand-mark"><Brain :size="24" /></div>
      <p class="eyebrow">QIMING CONTROL</p>
      <h1>启明控制台</h1>
      <form @submit.prevent="signIn">
        <label>管理员账号<input v-model="login.username" autocomplete="username" /></label>
        <label>密码<input v-model="login.password" type="password" autocomplete="current-password" /></label>
        <p v-if="login.error" class="error">{{ login.error }}</p>
        <button class="primary wide" :disabled="login.busy"><ShieldCheck :size="17" />登录</button>
      </form>
    </section>
  </main>

  <div v-else class="app-shell">
    <aside>
      <header><div class="brand-mark"><Brain :size="21" /></div><div><strong>启明</strong><span>控制台</span></div></header>
      <nav>
        <button v-for="item in tabs" :key="item.id" :class="{ active: tab === item.id }" @click="selectTab(item.id)">
          <component :is="item.icon" :size="18" />{{ item.label }}
        </button>
      </nav>
      <footer><span>{{ me?.username }}</span><button class="icon" title="退出" @click="signOut"><LogOut :size="18" /></button></footer>
    </aside>

    <section class="workspace">
      <div v-if="notice" class="notice"><span>{{ notice }}</span><button class="icon" @click="notice = ''"><X :size="16" /></button></div>
      <div v-if="loading" class="progress"><span /></div>

      <template v-if="tab === 'overview' && overview">
        <div class="page-head"><div><p class="eyebrow">SYSTEM PULSE</p><h1>总览</h1></div><button class="icon outlined" title="刷新" @click="loadOverview"><RefreshCw :size="18" /></button></div>
        <div class="metrics">
          <article><Users /><span>用户</span><strong>{{ overview.user_count }}</strong></article>
          <article><Activity /><span>模型调用</span><strong>{{ overview.usage.call_count }}</strong></article>
          <article><Database /><span>累计 Tokens</span><strong>{{ overview.usage.total_tokens.toLocaleString() }}</strong></article>
          <article><HeartPulse /><span>最近心跳</span><strong class="small">{{ overview.last_global_heartbeat?.created_at || '尚未运行' }}</strong></article>
        </div>
        <section class="band"><div class="section-title"><ServerCog /><h2>运行状态</h2></div><dl class="facts"><div><dt>失败调用</dt><dd>{{ overview.usage.failure_count }}</dd></div><div><dt>输入 Tokens</dt><dd>{{ overview.usage.prompt_tokens.toLocaleString() }}</dd></div><div><dt>输出 Tokens</dt><dd>{{ overview.usage.completion_tokens.toLocaleString() }}</dd></div><div><dt>配置更新时间</dt><dd>{{ overview.runtime_config_updated_at || '默认配置' }}</dd></div></dl></section>
      </template>

      <template v-if="tab === 'users'">
        <div class="page-head"><div><p class="eyebrow">PARTICIPANTS</p><h1>用户管理</h1></div><div class="search"><Search :size="17" /><input v-model="users.search" placeholder="用户名或 ID" @keyup.enter="loadUsers(true)" /></div></div>
        <div class="table-wrap"><table><thead><tr><th>用户</th><th>角色</th><th>会话</th><th>消息</th><th>最后活动</th><th></th></tr></thead><tbody><tr v-for="user in users.items" :key="user.user_id"><td><button class="user-link" @click="openUser(user)"><CircleUserRound :size="18" /><span><strong>{{ user.username }}</strong><small>{{ user.user_id }}</small></span></button></td><td><span class="badge">{{ user.role || 'user' }}</span></td><td>{{ user.conversation_count }}</td><td>{{ user.message_count }}</td><td>{{ user.last_message_at || '—' }}</td><td><div class="row-actions"><button class="icon" title="导出聊天全文" @click="downloadUrl(`/admin/users/${user.user_id}/transcript`)"><FileText :size="17" /></button><button class="icon" title="导出全部数据" @click="downloadUrl(`/admin/users/${user.user_id}/export`)"><Download :size="17" /></button><button class="icon" title="修改密码" @click="resetPassword(user)"><KeyRound :size="17" /></button></div></td></tr></tbody></table></div>
        <div class="pager"><span>共 {{ users.total }} 位</span><div><button class="icon" :disabled="users.page <= 1" @click="users.page--; loadUsers()"><ChevronLeft /></button><span>{{ users.page }} / {{ pageCount }}</span><button class="icon" :disabled="users.page >= pageCount" @click="users.page++; loadUsers()"><ChevronRight /></button></div></div>
        <div v-if="selectedUser" class="drawer-backdrop" @click.self="selectedUser = null"><aside class="drawer"><header><div><h2>{{ selectedUser.username }}</h2><code>{{ selectedUser.user_id }}</code></div><button class="icon" @click="selectedUser = null"><X /></button></header><dl class="facts vertical"><div><dt>角色</dt><dd>{{ selectedUser.role || 'user' }}</dd></div><div><dt>创建时间</dt><dd>{{ selectedUser.created_at }}</dd></div><div><dt>最近登录</dt><dd>{{ selectedUser.last_login_at || '—' }}</dd></div><div><dt>会话 / 消息</dt><dd>{{ selectedUser.conversation_count }} / {{ selectedUser.message_count }}</dd></div></dl><h3>数据文件</h3><ul class="file-list"><li v-for="file in selectedUser.files" :key="file.path"><component :is="file.type === 'dir' ? Folder : FileText" :size="15" />{{ file.path }}</li></ul></aside></div>
      </template>

      <template v-if="tab === 'config' && config">
        <div class="page-head"><div><p class="eyebrow">RUNTIME</p><h1>启明配置</h1></div><button class="primary" @click="saveConfig"><Save :size="17" />保存并热更新</button></div>
        <section class="band"><div class="section-title"><Database /><h2>上下文</h2></div><div class="form-grid"><label>柔性上限<input v-model.number="config.context.soft_limit_tokens" type="number" /></label><label>硬上限<input v-model.number="config.context.hard_limit_tokens" type="number" /></label><label>最少完整轮数<input v-model.number="config.context.min_recent_rounds" type="number" /></label><label>目标完整轮数<input v-model.number="config.context.target_recent_rounds" type="number" /></label><label>工具预留<input v-model.number="config.context.tool_loop_reserve_tokens" type="number" /></label><label>安全余量<input v-model.number="config.context.safety_margin_tokens" type="number" /></label></div></section>
        <section v-for="provider in config.providers" :key="provider.id" class="band provider"><div class="section-title"><ServerCog /><h2>{{ provider.name }}</h2><span v-if="provider.id === config.active_provider_id" class="badge success"><Check :size="13" />正在使用</span></div><div class="form-grid"><label>Provider ID<input v-model="provider.id" /></label><label>兼容协议<select v-model="provider.kind"><option value="openai_compatible">OpenAI Compatible</option></select></label><label class="span-2">Base URL<input v-model="provider.base_url" /></label><label>模型<input v-model="provider.model" list="model-list" /></label><label>上下文窗口<input v-model.number="provider.context_window_tokens" type="number" /></label><label>最大输出<input v-model.number="provider.max_output_tokens" type="number" /></label><label>API Key<input v-model="apiKeys[provider.id]" type="password" :placeholder="provider.has_api_key ? provider.api_key_mask : '尚未设置'" /></label></div><datalist id="model-list"><option v-for="model in modelOptions[provider.id]?.models || []" :key="model" :value="model" /></datalist><div class="section-actions"><button class="secondary" @click="discoverModels(provider, true)"><RefreshCw :size="16" />读取模型</button><button class="secondary" @click="testProvider(provider)"><Activity :size="16" />测试连接</button></div></section>
      </template>

      <template v-if="tab === 'home'">
        <div class="page-head"><div><p class="eyebrow">SERVER BRAIN</p><h1>启明 Home</h1></div><div class="head-actions"><button class="secondary" @click="runHeartbeat('users')"><Users :size="16" />用户心跳</button><button class="primary" @click="runHeartbeat('global')"><HeartPulse :size="16" />全局心跳</button></div></div>
        <div class="home-layout"><section class="file-browser"><div class="browser-tools"><select v-model="home.root" @change="loadHome"><option value="ai_global">全局记忆</option><option value="prompt_modules">提示词模块</option><option value="logs">运行日志</option><option value="queues">任务队列</option></select><div class="search compact"><Search :size="15" /><input v-model="home.filter" placeholder="筛选文件" /></div></div><button v-for="item in filteredHome" :key="item.path" :class="['file-row', { selected: home.selected?.path === item.path }]" @click="openHomeFile(item)"><component :is="item.type === 'dir' ? Folder : FileText" :size="16" /><span>{{ item.path }}</span><small v-if="item.size !== null">{{ item.size }} B</small></button></section><section class="file-preview"><header><div><strong>{{ home.selected?.name || '选择文件' }}</strong><small>{{ home.selected?.path }}</small></div></header><pre>{{ home.content || ' ' }}</pre></section></div>
        <div class="split-bands"><section class="band"><div class="section-title"><HeartPulse /><h2>心跳</h2></div><dl class="facts vertical"><div><dt>全局状态</dt><dd>{{ heartbeat?.global?.status || '尚未运行' }}</dd></div><div><dt>最后运行</dt><dd>{{ heartbeat?.global?.created_at || '—' }}</dd></div><div><dt>用户记录</dt><dd>{{ heartbeat?.users?.length || 0 }}</dd></div></dl></section><section class="band"><div class="section-title"><Activity /><h2>调用账本</h2></div><dl class="facts vertical"><div><dt>调用</dt><dd>{{ usage?.summary?.call_count || 0 }}</dd></div><div><dt>Tokens</dt><dd>{{ usage?.summary?.total_tokens?.toLocaleString() || 0 }}</dd></div><div><dt>失败</dt><dd>{{ usage?.summary?.failure_count || 0 }}</dd></div></dl></section></div>
      </template>
    </section>
  </div>
</template>
